"""Actions that edit Connect itself: playlists and their slides, media, folders and automations.

Every edit reads the current state from the console first and changes only what was asked, because Connect replaces
a whole playlist or automation on save. Changes made meanwhile in the Connect app are therefore kept.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .client import (
    WEEKDAYS, ConnectError, assets_of, change_automation, change_slide, clip_seconds, content_of, day_names,
    is_audio, is_video, members_of, new_slide, set_image_durations, slides_of,
)
from .const import DOMAIN
from .coordinator import describe_shadow, is_named, layout_name, playlist_label

if TYPE_CHECKING:
    from .coordinator import ConnectCoordinator

_LOGGER = logging.getLogger(__name__)

MEDIA_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".mp4", ".mp3", ".m4a", ".wav")
MAX_UPLOAD = 2 * 1024**3  # bytes; Connect itself takes large clips, but the file is read into memory once

_seconds = vol.All(vol.Coerce(int), vol.Range(min=1, max=86400))
_position = vol.All(vol.Coerce(int), vol.Range(min=1))
_days = vol.All(cv.ensure_list, [vol.All(cv.string, vol.Lower, vol.In(WEEKDAYS))])

EDIT_SLIDE_SCHEMA = vol.Schema({
    vol.Required("playlist"): cv.string, vol.Required("position"): _position,
    vol.Optional("duration"): _seconds, vol.Optional("mute"): cv.boolean, vol.Optional("move_to"): _position,
})
REMOVE_SLIDE_SCHEMA = vol.Schema({vol.Required("playlist"): cv.string, vol.Required("position"): _position})
ADD_SLIDE_SCHEMA = vol.Schema({
    vol.Required("playlist"): cv.string, vol.Required("media"): cv.string, vol.Optional("position"): _position,
    vol.Optional("duration"): _seconds, vol.Optional("mute"): cv.boolean,
})
SET_SLIDES_SCHEMA = vol.Schema({
    vol.Required("playlist"): cv.string,
    vol.Required("slides"): [vol.Schema({vol.Required("media"): cv.string, vol.Optional("duration"): _seconds,
                                         vol.Optional("mute"): cv.boolean}, extra=vol.ALLOW_EXTRA)],
    vol.Optional("name"): cv.string,
})
EDIT_PLAYLIST_SCHEMA = vol.Schema({
    vol.Required("playlist"): cv.string, vol.Optional("name"): cv.string, vol.Optional("image_duration"): _seconds,
    vol.Optional("background_music"): cv.string,
})
CREATE_PLAYLIST_SCHEMA = vol.Schema({
    vol.Required("name"): cv.string, vol.Optional("folder"): cv.string,
    vol.Optional("media", default=[]): vol.All(cv.ensure_list, [cv.string]), vol.Optional("duration"): _seconds,
})
DUPLICATE_PLAYLIST_SCHEMA = vol.Schema({vol.Required("playlist"): cv.string, vol.Required("name"): cv.string})
DELETE_PLAYLIST_SCHEMA = vol.Schema({vol.Required("playlist"): cv.string})
UPLOAD_MEDIA_SCHEMA = vol.Schema({
    vol.Required("file"): cv.string, vol.Optional("name"): cv.string, vol.Optional("folder"): cv.string,
    vol.Optional("playlist"): cv.string, vol.Optional("duration"): _seconds,
})
RENAME_MEDIA_SCHEMA = vol.Schema({vol.Required("media"): cv.string, vol.Required("name"): cv.string})
DELETE_MEDIA_SCHEMA = vol.Schema({vol.Required("media"): cv.string})
MOVE_SCHEMA = vol.Schema({
    vol.Required("folder"): cv.string,
    vol.Optional("media", default=[]): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("playlists", default=[]): vol.All(cv.ensure_list, [cv.string]),
})
CREATE_FOLDER_SCHEMA = vol.Schema({vol.Required("name"): cv.string, vol.Optional("parent"): cv.string})
RENAME_FOLDER_SCHEMA = vol.Schema({vol.Required("folder"): cv.string, vol.Required("name"): cv.string})
DELETE_FOLDER_SCHEMA = vol.Schema({vol.Required("folder"): cv.string})
EDIT_AUTOMATION_SCHEMA = vol.Schema({
    vol.Required("automation"): cv.string,
    vol.Optional("name"): cv.string,
    vol.Optional("enabled"): cv.boolean,
    vol.Optional("time"): cv.time,
    vol.Optional("date"): cv.date,
    vol.Optional("days"): _days,
    vol.Optional("schedule", default=1): _position,
    vol.Optional("content"): cv.string,
    vol.Optional("screen_off", default=False): cv.boolean,
    vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("group"): cv.string,
})
DELETE_AUTOMATION_SCHEMA = vol.Schema({vol.Required("automation"): cv.string})
GET_LIBRARY_SCHEMA = vol.Schema({
    vol.Optional("media", default=True): cv.boolean,
    vol.Optional("all_playlists", default=False): cv.boolean,
})


def _err(err: Exception) -> HomeAssistantError:
    return HomeAssistantError(str(err))


def _pick(items: list[dict], want: str, what: str, label=lambda x: x.get("name")) -> dict:
    """An item by id or name (case does not matter). Two items with that name: say so, ask for the id."""
    w = want.strip()
    hit = [x for x in items if x.get("id") == w]
    if hit:
        return hit[0]
    hit = [x for x in items if (label(x) or "").casefold() == w.casefold()]
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise HomeAssistantError(f"{len(hit)} {what}s are called '{want}'; use the id: "
                                 + ", ".join(x.get("id", "") for x in hit[:5]))
    raise HomeAssistantError(f"no {what} '{want}'")


class Editor:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    # ---------- finding things ----------
    def coordinators(self) -> list[ConnectCoordinator]:
        return [e.runtime_data for e in self.hass.config_entries.async_loaded_entries(DOMAIN)]

    async def _find(self, want: str, kind: str, items, label=None) -> tuple[ConnectCoordinator, dict]:
        """Look up by name or id; if it is not known yet (just made or renamed), read the console once more."""
        for attempt in (0, 1):
            errors = []
            for coord in self.coordinators():
                try:
                    return coord, _pick(list(items(coord).values()), want, kind, *((label,) if label else ()))
                except HomeAssistantError as err:
                    errors.append(str(err))
            if attempt == 0 and errors:
                for coord in self.coordinators():
                    coord.refresh_content_soon()
                    await coord.async_refresh()
        raise HomeAssistantError(errors[0] if errors else "no UniFi Connect console is set up")

    async def playlist(self, want: str) -> tuple[ConnectCoordinator, dict]:
        return await self._find(want, "playlist", lambda c: c.data.playlists, playlist_label)

    async def automation(self, want: str) -> tuple[ConnectCoordinator, dict]:
        return await self._find(want, "automation", lambda c: c.data.automations)

    def first(self) -> ConnectCoordinator:
        coords = self.coordinators()
        if not coords:
            raise HomeAssistantError("no UniFi Connect console is set up")
        return coords[0]

    @staticmethod
    async def media(coord: ConnectCoordinator, want: str) -> dict:
        items = await coord.client.media()
        coord.remember_media(items)
        return _pick(items, want, "media item")

    @staticmethod
    async def folder(coord: ConnectCoordinator, want: str) -> dict:
        folders = await coord.client.folders()
        if want.strip() in ("/", "root", "top"):
            return next(f for f in folders if f.get("type") == "ROOT")
        return _pick(folders, want, "folder")

    @staticmethod
    async def done(coord: ConnectCoordinator) -> None:
        coord.refresh_content_soon()
        # Refresh now (not debounced), so the next action sees new and renamed items at once.
        await coord.async_refresh()

    # ---------- playlists ----------
    async def save_slides(self, coord: ConnectCoordinator, playlist: dict, slides: list[dict],
                          name: str | None = None) -> dict:
        try:
            await coord.client.save_playlist(playlist, slides, name)
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"playlist": name or playlist.get("name"), "slides": len(slides),
                "seconds": sum(int(x["duration"]) for x in slides)}

    async def fresh(self, want: str) -> tuple[ConnectCoordinator, dict]:
        coord, cached = await self.playlist(want)
        try:
            return coord, await coord.client.playlist(cached["id"])
        except ConnectError as err:
            raise _err(err) from err

    async def edit_slide(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.fresh(call.data["playlist"])
        try:
            slides = change_slide(slides_of(pl), call.data["position"], assets_of(pl), duration=call.data.get("duration"),
                                  mute=call.data.get("mute"), move_to=call.data.get("move_to"))
        except ConnectError as err:
            raise _err(err) from err
        return await self.save_slides(coord, pl, slides)

    async def remove_slide(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.fresh(call.data["playlist"])
        slides = slides_of(pl)
        pos = call.data["position"]
        if not 1 <= pos <= len(slides):
            raise HomeAssistantError(f"position {pos}: the playlist has {len(slides)} slides")
        if len(slides) == 1:
            raise HomeAssistantError("this is the last slide; a playlist needs at least one (delete the playlist instead)")
        del slides[pos - 1]
        return await self.save_slides(coord, pl, slides)

    async def add_slide(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.fresh(call.data["playlist"])
        asset = await self.media(coord, call.data["media"])
        slides = slides_of(pl)
        try:
            slide = new_slide(asset, call.data.get("duration"), call.data.get("mute"))
        except ConnectError as err:
            raise _err(err) from err
        pos = call.data.get("position") or len(slides) + 1
        slides.insert(min(pos, len(slides) + 1) - 1, slide)
        return await self.save_slides(coord, pl, slides)

    async def set_slides(self, call: ServiceCall) -> ServiceResponse:
        """The whole slide list at once (the editor card uses this)."""
        coord, pl = await self.fresh(call.data["playlist"])
        media = {m["id"]: m for m in await coord.client.media() if m.get("id")}
        media.update(assets_of(pl))
        coord.remember_media(media.values())
        old = {x["id"]: x for x in slides_of(pl)}
        slides = []
        for i, want in enumerate(call.data["slides"], 1):
            try:
                asset = media.get(want["media"]) or _pick(list(media.values()), want["media"], "media item")
                s = new_slide(asset, want.get("duration"), want.get("mute"))
            except ConnectError as err:
                raise HomeAssistantError(f"slide {i}: {err}") from err
            if asset["id"] in old:
                s["transition"] = old[asset["id"]]["transition"]
                if is_video(asset):  # keep what Connect has for a clip already in the list
                    s["duration"] = old[asset["id"]]["duration"]
            slides.append(s)
        if not slides:
            raise HomeAssistantError("a playlist needs at least one slide")
        return await self.save_slides(coord, pl, slides, call.data.get("name"))

    async def edit_playlist(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.fresh(call.data["playlist"])
        slides = slides_of(pl)
        if "background_music" in call.data:
            want = call.data["background_music"].strip()
            music = None
            if want.casefold() not in ("", "none", "off", "geen", "uit"):
                music = await self.media(coord, want)
                if not is_audio(music):
                    raise HomeAssistantError(f"{music.get('name')} is not a sound file (mp3, m4a, wav)")
            if "image_duration" in call.data:
                slides = set_image_durations(slides, assets_of(pl), call.data["image_duration"])
            try:
                await coord.client.save_playlist(pl, slides, call.data.get("name"), bgm=music and music["id"],
                                                 change_bgm=True)
            except ConnectError as err:
                raise _err(err) from err
            await self.done(coord)
            return {"playlist": call.data.get("name") or pl.get("name"), "background_music": music and music.get("name")}
        if "image_duration" in call.data:
            slides = set_image_durations(slides, assets_of(pl), call.data["image_duration"])
            return await self.save_slides(coord, pl, slides, call.data.get("name"))
        if call.data.get("name"):
            try:
                await coord.client.rename_playlist(pl["id"], call.data["name"])
            except ConnectError as err:
                raise _err(err) from err
            await self.done(coord)
        return {"playlist": call.data.get("name") or pl.get("name")}

    async def create_playlist(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        if any(p.get("name", "").casefold() == call.data["name"].casefold() for p in coord.data.playlists.values()):
            raise HomeAssistantError(f"a playlist called '{call.data['name']}' exists already")
        folder = (await self.folder(coord, call.data["folder"]))["id"] if call.data.get("folder") else None
        assets = [await self.media(coord, m) for m in call.data["media"]]
        try:
            slides = [new_slide(a, call.data.get("duration")) for a in assets]
            pid = await coord.client.create_playlist(call.data["name"], folder)
            if slides:
                await coord.client.save_playlist({"id": pid, "name": call.data["name"], "bgm": None}, slides)
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"playlist": call.data["name"], "id": pid, "slides": len(slides)}

    async def duplicate_playlist(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.fresh(call.data["playlist"])
        if any(p.get("name", "").casefold() == call.data["name"].casefold() for p in coord.data.playlists.values()):
            raise HomeAssistantError(f"a playlist called '{call.data['name']}' exists already")
        try:
            pid = await coord.client.create_playlist(call.data["name"], pl.get("folder"))
            slides = slides_of(pl)
            if slides:
                await coord.client.save_playlist({"id": pid, "name": call.data["name"], "bgm": pl.get("bgm")}, slides)
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"playlist": call.data["name"], "id": pid, "slides": len(slides), "copy_of": pl.get("name")}

    async def delete_playlist(self, call: ServiceCall) -> ServiceResponse:
        coord, pl = await self.playlist(call.data["playlist"])
        used = self.users_of(coord, playlist_id=pl["id"])
        if used:
            raise HomeAssistantError(f"'{playlist_label(pl)}' is still in use: {'; '.join(used)}. Change those first.")
        try:
            await coord.client.delete_playlist(pl["id"])
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"deleted": playlist_label(pl)}

    @staticmethod
    def users_of(coord: ConnectCoordinator, *, playlist_id: str) -> list[str]:
        """Screens that show a playlist and automations that switch to it."""
        data = coord.data
        out = [f"screen {d.get('name')}" for d in data.devices.values() if content_of(d) == ("playlist", playlist_id)]
        out += [f"automation {a.get('name')}" for a in data.automations.values()
                if any((t.get("shadow") or {}).get("playlistId") == playlist_id
                       for t in (a.get("actions") or {}).get("devices") or [] if isinstance(t, dict))]
        return out + layouts_using(coord, playlist_id)

    # ---------- media and folders ----------
    def _local_file(self, ref: str) -> Path:
        """A file Home Assistant may read: a path in an allowed folder, or a local media-source id."""
        ref = ref.strip()
        if ref.startswith("media-source://media_source/"):
            rest = ref[len("media-source://media_source/"):]
            source, _, sub = rest.partition("/")
            base = self.hass.config.media_dirs.get(source)
            if not base:
                raise HomeAssistantError(f"no local media folder '{source}'")
            path = Path(base) / sub
        else:
            path = Path(ref)
        path = path.resolve()
        if not self.hass.config.is_allowed_path(str(path)):
            raise HomeAssistantError(f"Home Assistant may not read {path}; put it in /media or add the folder to "
                                     "allowlist_external_dirs")
        if path.suffix.lower() not in MEDIA_SUFFIXES:
            raise HomeAssistantError("file type not supported (jpg, png, gif, bmp, mp4, mp3, m4a, wav)")
        return path

    async def upload_media(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        path = self._local_file(call.data["file"])
        name = call.data.get("name") or path.name
        if Path(name).suffix.lower() != path.suffix.lower():
            name += path.suffix.lower()

        def read() -> bytes:
            if not path.is_file():
                raise HomeAssistantError(f"no file {path}")
            if path.stat().st_size > MAX_UPLOAD:
                raise HomeAssistantError("the file is larger than 2 GB")
            return path.read_bytes()

        blob = await self.hass.async_add_executor_job(read)
        folder = (await self.folder(coord, call.data["folder"]))["id"] if call.data.get("folder") else ""
        try:
            await coord.client.upload_media(blob, name, folder)
            item = await coord.client.wait_for_media(name)
        except ConnectError as err:
            raise _err(err) from err
        coord.remember_media([item])
        out = {"media": name, "id": item.get("id"), "state": item.get("state")}
        if call.data.get("playlist"):
            pcoord, pl = await self.fresh(call.data["playlist"])
            slides = slides_of(pl) + [new_slide(item, call.data.get("duration"))]
            out.update(await self.save_slides(pcoord, pl, slides))
        else:
            await self.done(coord)
        return out

    async def rename_media(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        item = await self.media(coord, call.data["media"])
        try:
            await coord.client.rename_media(item["id"], call.data["name"])
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"media": call.data["name"], "was": item.get("name")}

    async def delete_media(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        item = await self.media(coord, call.data["media"])
        used = [playlist_label(p) for p in await coord.client.playlists()
                if any((c.get("asset") or {}).get("id") == item["id"] for c in p.get("contents") or [])]
        used += layouts_using(coord, item["id"])
        if used:
            raise HomeAssistantError(f"'{item.get('name')}' is still used in: {', '.join(used[:10])}. Remove it there first.")
        try:
            await coord.client.delete_media(item["id"])
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"deleted": item.get("name")}

    async def move_to_folder(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        folder = await self.folder(coord, call.data["folder"])
        media = [(await self.media(coord, m))["id"] for m in call.data["media"]]
        playlists = [(await self.playlist(p))[1]["id"] for p in call.data["playlists"]]
        if not media and not playlists:
            raise HomeAssistantError("give media or playlists to move")
        try:
            await coord.client.move_to_folder(folder["id"], media=media, playlists=playlists)
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"folder": folder.get("name"), "media": len(media), "playlists": len(playlists)}

    async def create_folder(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        parent = (await self.folder(coord, call.data["parent"]))["id"] if call.data.get("parent") else None
        try:
            fid = await coord.client.create_folder(call.data["name"], parent)
        except ConnectError as err:
            raise _err(err) from err
        return {"folder": call.data["name"], "id": fid}

    async def rename_folder(self, call: ServiceCall) -> ServiceResponse:
        coord = self.first()
        folder = await self.folder(coord, call.data["folder"])
        try:
            await coord.client.rename_folder(folder["id"], call.data["name"])
        except ConnectError as err:
            raise _err(err) from err
        return {"folder": call.data["name"], "was": folder.get("name")}

    async def delete_folder(self, call: ServiceCall) -> ServiceResponse:
        """Only an empty folder: Connect would delete what is in it."""
        coord = self.first()
        folder = await self.folder(coord, call.data["folder"])
        if folder.get("type") == "ROOT":
            raise HomeAssistantError("the top folder cannot be deleted")
        fid = folder["id"]
        inside = (sum(1 for m in await coord.client.media() if m.get("folder") == fid)
                  + sum(1 for p in coord.data.playlists.values() if p.get("folder") == fid)
                  + sum(1 for x in coord.data.layouts.values() if x.get("folder") == fid)
                  + sum(1 for f in await coord.client.folders() if f.get("parent") == fid))
        if inside:
            raise HomeAssistantError(f"'{folder.get('name')}' is not empty ({inside} items); move them out first")
        try:
            await coord.client.delete_folders([fid])
        except ConnectError as err:
            raise _err(err) from err
        return {"deleted": folder.get("name")}

    # ---------- automations ----------
    async def edit_automation(self, call: ServiceCall) -> ServiceResponse:
        from . import _content, _group, _screens_of  # noqa: PLC0415  (defined in __init__, which imports this module)

        coord, cached = await self.automation(call.data["automation"])
        try:
            current = await coord.client.automation(cached["id"])
        except ConnectError as err:
            raise _err(err) from err
        kw: dict[str, Any] = {}
        if "content" in call.data:
            kind, cid = _content(coord, call.data["content"])
            kw["playlist_id" if kind == "playlist" else "layout_id"] = cid
        if call.data["screen_off"]:
            if "content" in call.data:
                raise HomeAssistantError("give content or screen_off, not both")
            kw["screen_off"] = True
        if "device_id" in call.data or "group" in call.data:
            ids = _screens_of(self.hass, call.data["device_id"])[1] if call.data.get("device_id") else []
            if call.data.get("group"):
                ids += members_of(coord.data.devices, _group(coord, call.data["group"])["id"])
            if not ids:
                raise HomeAssistantError("an automation needs at least one screen")
            kw["device_ids"] = ids
        at = call.data.get("time")
        try:
            new = change_automation(current, name=call.data.get("name"), enabled=call.data.get("enabled"),
                                    hour=at.hour if at else None, minute=at.minute if at else None,
                                    schedule=call.data["schedule"] - 1, on_date=call.data.get("date"),
                                    days=call.data.get("days"), **kw)
            if new == current:
                return {"automation": current.get("name"), "changed": False}
            await coord.client.update_automation(new)
        except ConnectError as err:
            msg = str(err)
            if "CONFLICT" in msg.upper():
                msg = ("Connect refuses: another automation already switches these screens at that moment "
                       f"(AUTOMATION_CONFLICT). Change the time or the screens. {msg}")
            raise HomeAssistantError(msg) from err
        await self.done(coord)
        return {"automation": new.get("name"), "changed": True, "summary": describe_automation(coord, new)}

    async def delete_automation(self, call: ServiceCall) -> ServiceResponse:
        coord, a = await self.automation(call.data["automation"])
        try:
            await coord.client.delete_automation(a["id"])
        except ConnectError as err:
            raise _err(err) from err
        await self.done(coord)
        return {"deleted": a.get("name")}

    # ---------- reading ----------
    async def get_library(self, call: ServiceCall) -> ServiceResponse:
        """Read only: playlists with slides, media, folders and automations, for the editor card and scripts."""
        out: dict[str, Any] = {"consoles": []}
        for coord in self.coordinators():
            data = coord.data
            sign = getattr(coord, "signer", None)
            link = (lambda aid, kind: sign.link(aid, kind)) if sign else (lambda aid, kind: None)
            try:
                folders = await coord.client.folders()
                media = await coord.client.media() if call.data["media"] else []
            except ConnectError as err:
                raise _err(err) from err
            coord.remember_media(media)
            fname = {f.get("id"): ("/" if f.get("type") == "ROOT" else f.get("name")) for f in folders}
            showing = {content_of(d)[1] for d in data.devices.values()}
            playlists = []
            for p in data.playlists.values():
                if not call.data["all_playlists"] and not is_named(p) and p["id"] not in showing:
                    continue
                playlists.append({
                    "id": p["id"], "name": playlist_label(p), "named": is_named(p), "folder": fname.get(p.get("folder")),
                    "kind": p.get("type"),
                    "background_music": ((p.get("bgm") or {}).get("name") if isinstance(p.get("bgm"), dict) else p.get("bgm")),
                    "used_by": self.users_of(coord, playlist_id=p["id"]),
                    "slides": [{"position": i, "media": (c.get("asset") or {}).get("id"),
                                "name": (c.get("asset") or {}).get("name"), "duration": c.get("duration"),
                                "mute": c.get("mute"), "video": is_video(c.get("asset") or {}),
                                "has_audio": bool((c.get("asset") or {}).get("hasAudio")),
                                "clip_seconds": clip_seconds(c.get("asset") or {}),
                                "state": (c.get("asset") or {}).get("state"),
                                "thumb": link((c.get("asset") or {}).get("id"), "thumb")}
                               for i, c in enumerate(p.get("contents") or [], 1)]})
            playlists.sort(key=lambda x: (not x["named"], x["name"].casefold()))
            automations = [describe_automation(coord, a) for a in data.automations.values()]
            automations.sort(key=lambda x: (x["name"] or "").casefold())
            out["consoles"].append({
                "console": data.info.get("consoleName"),
                "playlists": playlists,
                "layouts": sorted("Layout: " + layout_name(x) for x in data.layouts.values()),
                "media": sorted(({"id": m.get("id"), "name": m.get("name"), "folder": fname.get(m.get("folder")),
                                  "video": is_video(m), "audio": is_audio(m), "has_audio": bool(m.get("hasAudio")),
                                  "clip_seconds": clip_seconds(m), "state": m.get("state"),
                                  "thumb": link(m.get("id"), "thumb")} for m in media if m.get("id")),
                                key=lambda m: (m["name"] or "").casefold()),
                "folders": sorted(v for v in fname.values() if v),
                "automations": automations,
                "screens": sorted(d.get("name") or i for i, d in data.devices.items()
                                  if "display" in (d.get("shadow") or {})),
                "groups": sorted(g.get("name") for g in data.groups if g.get("name")),
            })
        return out


def layouts_using(coord: ConnectCoordinator, item_id: str) -> list[str]:
    """Layouts whose canvas holds this media item or playlist (their elements carry the id)."""
    return [f"layout {layout_name(x)}" for x in coord.data.layouts.values()
            if x.get("id") != item_id and item_id in json.dumps(x.get("metadata") or x)]


def describe_automation(coord: ConnectCoordinator, a: dict) -> dict:
    """An automation in plain fields: when, which screens, to what."""
    data = coord.data
    when = []
    for s in (a.get("events") or {}).get("schedules") or []:
        item = {"time": f"{int(s.get('hour', 0)):02d}:{int(s.get('minute', 0)):02d}"}
        first, last = str(s.get("notBefore") or "")[:10], str(s.get("notAfter") or "")[:10]
        if first and first == last:
            item["date"] = first
        else:
            if first:
                item["from"] = first
            if last:
                item["until"] = last
            days = day_names(s.get("dayOfWeek"))
            item["days"] = days if days is not None else list(WEEKDAYS)
        when.append(item)
    targets = [t for t in (a.get("actions") or {}).get("devices") or [] if isinstance(t, dict)]
    shows = sorted({describe_shadow(data, t.get("shadow") or {}) for t in targets})
    return {"id": a.get("id"), "name": a.get("name"), "enabled": a.get("enabled", True), "schedules": when,
            "by_hand_only": not when, "shows": shows,
            "screens": [(data.devices.get(t.get("device")) or {}).get("name") or t.get("device") for t in targets]}


SERVICES: list[tuple[str, str, vol.Schema, SupportsResponse]] = [
    ("edit_slide", "edit_slide", EDIT_SLIDE_SCHEMA, SupportsResponse.OPTIONAL),
    ("remove_slide", "remove_slide", REMOVE_SLIDE_SCHEMA, SupportsResponse.OPTIONAL),
    ("add_slide", "add_slide", ADD_SLIDE_SCHEMA, SupportsResponse.OPTIONAL),
    ("set_slides", "set_slides", SET_SLIDES_SCHEMA, SupportsResponse.OPTIONAL),
    ("edit_playlist", "edit_playlist", EDIT_PLAYLIST_SCHEMA, SupportsResponse.OPTIONAL),
    ("create_playlist", "create_playlist", CREATE_PLAYLIST_SCHEMA, SupportsResponse.OPTIONAL),
    ("duplicate_playlist", "duplicate_playlist", DUPLICATE_PLAYLIST_SCHEMA, SupportsResponse.OPTIONAL),
    ("delete_playlist", "delete_playlist", DELETE_PLAYLIST_SCHEMA, SupportsResponse.OPTIONAL),
    ("upload_media", "upload_media", UPLOAD_MEDIA_SCHEMA, SupportsResponse.OPTIONAL),
    ("rename_media", "rename_media", RENAME_MEDIA_SCHEMA, SupportsResponse.OPTIONAL),
    ("delete_media", "delete_media", DELETE_MEDIA_SCHEMA, SupportsResponse.OPTIONAL),
    ("move_to_folder", "move_to_folder", MOVE_SCHEMA, SupportsResponse.OPTIONAL),
    ("create_folder", "create_folder", CREATE_FOLDER_SCHEMA, SupportsResponse.OPTIONAL),
    ("rename_folder", "rename_folder", RENAME_FOLDER_SCHEMA, SupportsResponse.OPTIONAL),
    ("delete_folder", "delete_folder", DELETE_FOLDER_SCHEMA, SupportsResponse.OPTIONAL),
    ("edit_automation", "edit_automation", EDIT_AUTOMATION_SCHEMA, SupportsResponse.OPTIONAL),
    ("delete_automation", "delete_automation", DELETE_AUTOMATION_SCHEMA, SupportsResponse.OPTIONAL),
    ("get_library", "get_library", GET_LIBRARY_SCHEMA, SupportsResponse.ONLY),
]


def register_edit_services(hass: HomeAssistant) -> None:
    editor = Editor(hass)
    for service, method, schema, response in SERVICES:
        hass.services.async_register(DOMAIN, service, getattr(editor, method), schema=schema, supports_response=response)
