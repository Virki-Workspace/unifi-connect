"""MCP server for UniFi Connect (digital signage on Display Cast and other Connect screens).

Unofficial. Not affiliated with or endorsed by Ubiquiti Inc. Use at your own risk.

Reading runs at once. Every change is two steps: the call without ``confirm_token``
returns a preview and a one-time token; only the same call with that token, after the
person has said yes, is carried out. Changes are written to a local log and are never
retried automatically.

Configuration (environment):
  UNIFI_CONNECT_HOST         console address, e.g. 192.0.2.10 or console.example.lan
  UNIFI_CONNECT_USERNAME     local UniFi OS account with rights on Connect only
  UNIFI_CONNECT_PASSWORD     its password (or UNIFI_CONNECT_PASSWORD_FILE)
  UNIFI_CONNECT_VERIFY_SSL   "true" to check the console certificate (default false)
  UNIFI_CONNECT_STATE_DIR    where the change log goes (default ~/.local/state/unifi-connect-mcp)
  UNIFI_CONNECT_MCP_TOKEN    required for --http: clients send "Authorization: Bearer <token>"
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlparse

import aiohttp
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from unifi_connect_client import (
    ConnectClient,
    ConnectError,
    action_schemas,
    automation_runs,
    content_of,
    members_of,
    redact,
    rows,
    supported_actions,
)

__version__ = "0.4.0"

CONFIRM_TTL = 900
MAX_FILE = 300 * 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._~/-]*(\?[A-Za-z0-9._~=&%+,:-]*)?$")


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None and name == "UNIFI_CONNECT_PASSWORD" and os.environ.get("UNIFI_CONNECT_PASSWORD_FILE"):
        value = Path(os.environ["UNIFI_CONNECT_PASSWORD_FILE"]).read_text().strip()
    return value if value is not None else default


STATE = Path(_env("UNIFI_CONNECT_STATE_DIR", str(Path.home() / ".local/state/unifi-connect-mcp")))
CHANGES = STATE / "changes.jsonl"

_client: ConnectClient | None = None


def client() -> ConnectClient:
    global _client
    if _client is None:
        host, user, pw = _env("UNIFI_CONNECT_HOST"), _env("UNIFI_CONNECT_USERNAME"), _env("UNIFI_CONNECT_PASSWORD")
        if not (host and user and pw):
            raise ToolError("Set UNIFI_CONNECT_HOST, UNIFI_CONNECT_USERNAME and UNIFI_CONNECT_PASSWORD (or _PASSWORD_FILE).")
        _client = ConnectClient(host, user, pw, verify_ssl=(_env("UNIFI_CONNECT_VERIFY_SSL", "false").lower() == "true"))
    return _client


def clean_id(value: Any, name: str = "id") -> str:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise ToolError(f"{name}: an id as shown by the list tools")
    return value


def change_log(tool: str, args: dict, result: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with CHANGES.open("a") as f:
        f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "tool": tool, "args": args,
                            "result": result}, default=str) + "\n")


# ---------- preview and yes ----------
_pending: dict[str, tuple[str, float]] = {}


def _canon(tool: str, args: dict) -> str:
    return json.dumps([tool, args], sort_keys=True, default=str)


def gate(tool: str, args: dict, confirm_token: str | None, what: Any, warning: str | None = None) -> dict | None:
    """None when confirmed; otherwise a preview with a one-time token, valid 15 minutes for exactly these arguments."""
    now = time.time()
    for k, (_, exp) in list(_pending.items()):
        if exp < now:
            _pending.pop(k, None)
    if confirm_token:
        p = _pending.get(confirm_token)
        if not p or not hmac.compare_digest(p[0], _canon(tool, args)):
            raise ToolError("confirm_token unknown, expired or for other arguments: call again without it for a new preview")
        _pending.pop(confirm_token, None)
        return None
    tok = secrets.token_urlsafe(9)
    _pending[tok] = (_canon(tool, args), now + CONFIRM_TTL)
    out = {"preview": True, "change": what,
           "next": f"Show this to the person. Only after their explicit yes, call {tool} again with exactly the same "
                   f"arguments plus confirm_token=\"{tok}\" (valid 15 minutes)."}
    if warning:
        out["warning"] = warning
    return out


async def _do(tool: str, args: dict, confirm_token: str | None, what: Any, fn, warning: str | None = None) -> dict:
    preview = gate(tool, args, confirm_token, what, warning)
    if preview:
        return preview
    try:
        result = await fn()
    except ConnectError as err:
        change_log(tool, args, f"failed: {str(err)[:200]}")
        raise ToolError(str(err)) from err
    change_log(tool, args, "ok")
    return {"done": True, "result": result}


async def _get(path: str) -> Any:
    try:
        return redact(await client().get(path))  # configs/info and others can hold secrets
    except ConnectError as err:
        raise ToolError(str(err)) from err


# ---------- files ----------
async def fetch_source(source_url: str | None, data_base64: str | None, filename: str | None) -> tuple[bytes, str]:
    if bool(source_url) == bool(data_base64):
        raise ToolError("give either source_url (https) or data_base64")
    if data_base64:
        try:
            blob = base64.b64decode(data_base64, validate=True)
        except ValueError as err:
            raise ToolError("data_base64 is not valid base64") from err
        if not filename:
            raise ToolError("filename is needed with data_base64")
        return blob, filename
    if not source_url.startswith("https://"):
        raise ToolError("source_url must be https")
    async with aiohttp.ClientSession() as s, s.get(source_url, timeout=aiohttp.ClientTimeout(total=300)) as r:
        if r.status >= 400:
            raise ToolError(f"download answered {r.status}")
        blob = await r.content.read(MAX_FILE + 1)
        if len(blob) > MAX_FILE:
            raise ToolError("file larger than 300 MB")
        cd = r.headers.get("Content-Disposition") or ""
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', cd)
    name = filename or (unquote(m.group(1)) if m else unquote(PurePosixPath(urlparse(source_url).path).name))
    if not name or name in ("download", "/"):
        raise ToolError("could not tell the file name; give filename")
    return blob, name


# ---------- MCP ----------
mcp = MCPServer(
    name="unifi-connect",
    title="UniFi Connect (unofficial)",
    version=__version__,
    instructions=("UniFi Connect (unofficial): screens and groups, folders, media, playlists, layouts with text, clock and "
                  "ticker, fonts and automations. Reading is free. Every change returns a preview first: show it, and only "
                  "after the person's explicit yes call again with the confirm_token."),
)


@mcp.tool(description="Overview: screens (online, mode, current playlist or layout), groups, folders, playlists, layouts, automations.")
async def connect_overview() -> dict:
    devs = rows(await _get("/devices?shadow=true"))
    pls = {p.get("id"): p.get("name") for p in rows(await _get("/playlists"))}
    lays = {x.get("id"): (((x.get("metadata") or x).get("page") or {}).get("layout") or x.get("name"))
            for x in rows(await _get("/layouts"))}
    screens = []
    for d in devs:
        sh = d.get("shadow") or {}
        kind, cid = content_of(d)
        screens.append({"id": d.get("id"), "name": d.get("name"), "model": (d.get("type") or {}).get("fullName"),
                        "online": d.get("online"), "mode": sh.get("mode"), "display_on": sh.get("display"),
                        "content": {"kind": kind, "id": cid, "name": (pls if kind == "playlist" else lays).get(cid)},
                        "groups": [g.get("name") for g in d.get("groups") or []]})
    return {"screens": screens,
            "groups": [{"id": g.get("id"), "name": g.get("name")} for g in rows(await _get("/groups"))],
            "folders": [{"id": f.get("id"), "name": f.get("name"), "parent": f.get("parent"), "type": f.get("type")}
                        for f in rows(await _get("/folders"))],
            "playlists": [{"id": k, "name": v} for k, v in pls.items()],
            "layouts": [{"id": k, "name": v} for k, v in lays.items()],
            "automations": [{"id": a.get("id"), "name": a.get("name"), "enabled": a.get("enabled")}
                            for a in rows(await _get("/automation"))]}


@mcp.tool(description="All screens in full (settings in 'shadow', supported actions in type.supportedActions).")
async def connect_devices() -> list:
    return rows(await _get("/devices?shadow=true"))


@mcp.tool(description=("The actions one screen supports, with the JSON schema of each action's arguments (property names, "
                       "types, allowed values) as Connect reports it on the device groups."))
async def connect_device_actions(device_id: str) -> dict:
    clean_id(device_id, "device_id")
    d = next((x for x in rows(await _get("/devices?shadow=true")) if x.get("id") == device_id), None)
    if not d:
        raise ToolError("no screen with that id")
    schemas = action_schemas(rows(await _get("/groups")))
    return {"device": d.get("name"), "actions": {n: schemas.get(n) for n in sorted(supported_actions(d))}}


@mcp.tool(description=("Device groups with their screens. Connect does not list members on a group; they come from each "
                       "screen's groups[]. Setting a group's screens REPLACES the whole list."))
async def connect_groups() -> list:
    devs = rows(await _get("/devices?shadow=true"))
    names = {d.get("id"): d.get("name") for d in devs}
    out = []
    for g in rows(await _get("/groups")):
        ids = members_of(devs, g.get("id"))
        out.append({**g, "devices": [{"id": i, "name": names.get(i)} for i in ids]})
    return out


@mcp.tool(description=("Read only: the coming switches from automations (when, which automation, what each screen switches "
                       "to), in the console's time zone, for the next 'days' days (1-60). Automations without a schedule "
                       "only run by hand and are listed apart. NOTE: Connect's dayOfWeek numbering is assumed to be cron "
                       "style (0 = Sunday); not verified."))
async def connect_schedule(days: int = 7) -> dict:
    from datetime import timedelta, timezone
    from zoneinfo import ZoneInfo
    info = await _get("/configs/info")
    info = info.get("data", info) if isinstance(info, dict) else {}
    tz = ZoneInfo(info.get("timezone") or "UTC")
    autos = rows(await _get("/automation"))
    devs = {d.get("id"): d.get("name") for d in rows(await _get("/devices?shadow=true"))}
    now = datetime.now(timezone.utc)
    runs = automation_runs(autos, now, now + timedelta(days=max(1, min(int(days), 60))), tz)
    return {"timezone": str(tz),
            "switches": [{"at": r["at"].isoformat(), "automation": r["name"], "automation_id": r["automation"],
                          "screens": [{"id": x["device"], "name": devs.get(x["device"]), "shadow": x["shadow"]}
                                      for x in r["devices"]]} for r in runs],
            "manual_only": [a.get("name") for a in autos if not ((a.get("events") or {}).get("schedules"))],
            "disabled": [a.get("name") for a in autos if a.get("enabled") is False]}


@mcp.tool(description="Folders of the media library, with parent folder. The folder with type ROOT is the top folder.")
async def connect_folders() -> list:
    return rows(await _get("/folders"))


@mcp.tool(description="Media (images, videos, audio) in the library; optional folder_id. Check 'state': READY or FAILED.")
async def connect_media(folder_id: str | None = None) -> list:
    items = rows(await _get("/assets/media"))
    if folder_id:
        items = [x for x in items if (x.get("folderId") or x.get("folder")) == folder_id]
    return items


@mcp.tool(description="Playlists (slides with duration, mute and transition; background music).")
async def connect_playlists() -> list:
    return rows(await _get("/playlists"))


@mcp.tool(description="Layouts (canvas with image, video, playlist, text, clock, ticker, rectangle, overlay). Full JSON per layout.")
async def connect_layouts() -> list:
    return rows(await _get("/layouts"))


@mcp.tool(description="Fonts uploaded for use in layouts.")
async def connect_fonts() -> list:
    return rows(await _get("/layouts/fonts"))


@mcp.tool(description="Automations (name, screens with the settings they set, schedules with time, days and date range).")
async def connect_automations() -> list:
    return rows(await _get("/automation"))


# ---------- changes ----------
@mcp.tool(description=("Carry out an action on one or more screens, or on a whole group: for example display_on, display_off, "
                       "play {playlistId}, play_layout {layoutId}, volume {value}, rotate {scale}, signage_screen_fit {value}, reboot. "
                       "connect_device_actions gives every action with its argument schema."))
async def connect_device_action(action: str, args: dict | None = None, device_ids: list[str] | None = None,
                                group_id: str | None = None, confirm_token: str | None = None) -> dict:
    args = args or {}
    if bool(device_ids) == bool(group_id):
        raise ToolError("give device_ids or group_id")
    devs = {d.get("id"): d for d in rows(await _get("/devices?shadow=true"))}
    c = client()
    if device_ids:
        for i in device_ids:
            clean_id(i, "device_ids")
            if i not in devs:
                raise ToolError(f"screen {i} not found")
            if action not in supported_actions(devs[i]):
                raise ToolError(f"screen {devs[i].get('name')} does not support '{action}'")
        names = [devs[i].get("name") for i in device_ids]

        async def fn():
            return [await c.device_action(devs[i], action, args) for i in device_ids]
    else:
        clean_id(group_id, "group_id")
        group = next((g for g in rows(await _get("/groups")) if g.get("id") == group_id), None)
        if not group:
            raise ToolError("no group with that id")
        if not any(a.get("name") == action for a in group.get("supportedActions") or []):
            raise ToolError(f"group {group.get('name')} does not support '{action}'")
        names = [f"group {group.get('name')}"]

        async def fn():
            return await c.group_action(group, action, args)
    a = {"action": action, "args": args, "device_ids": device_ids, "group_id": group_id}
    return await _do("connect_device_action", a, confirm_token, f"{action} {json.dumps(args)} on {', '.join(map(str, names))}", fn)


@mcp.tool(description="Change a screen's settings or name (PUT on the device, e.g. {'name': ...}); fields as shown by connect_devices.")
async def connect_device_update(device_id: str, fields: dict, confirm_token: str | None = None) -> dict:
    clean_id(device_id, "device_id")
    return await _do("connect_device_update", {"device_id": device_id, "fields": fields}, confirm_token,
                     f"update screen {device_id}: {json.dumps(fields)[:300]}",
                     lambda: client().update_device(device_id, fields))


@mcp.tool(description=("Create, rename or delete a device group, or set its screens (devices: list of device ids). "
                       "set_devices REPLACES the whole member list: read connect_groups first and send all screens."))
async def connect_group(op: str, group_id: str | None = None, name: str | None = None, devices: list[str] | None = None,
                        confirm_token: str | None = None) -> dict:
    c = client()
    for d in devices or []:
        clean_id(d, "devices")

    async def create():
        if not name:
            raise ToolError("name")
        r = await c.change("POST", "/groups", {"name": name, "logo": None, "classifications": ["Displays"], "type": "LOCATION"})
        gid = ((r or {}).get("data") or {}).get("id") if isinstance(r, dict) else None
        if gid and devices:
            await c.change("PUT", f"/groups/{gid}/devices", {"devices": devices, "zones": [], "keypads": []})
        return r

    async def rename():
        cur = next((g for g in rows(await c.get("/groups")) if g.get("id") == group_id), None)
        if not cur or not name:
            raise ToolError("no group with that id, or no name")
        return await c.change("PUT", f"/groups/{group_id}",
                              {"name": name, "logo": cur.get("logo"), "classifications": cur.get("classifications") or ["Displays"]})

    if op == "create":
        fn = create
    elif op == "rename":
        clean_id(group_id)
        fn = rename
    elif op == "set_devices":
        clean_id(group_id)
        fn = lambda: c.change("PUT", f"/groups/{group_id}/devices", {"devices": devices or [], "zones": [], "keypads": []})
    elif op == "delete":
        clean_id(group_id)
        fn = lambda: c.change("DELETE", f"/groups/{group_id}")
    else:
        raise ToolError("op: create, rename, set_devices or delete")
    return await _do("connect_group", {"op": op, "group_id": group_id, "name": name, "devices": devices}, confirm_token,
                     f"group {op} {group_id or ''} {name or ''}", fn,
                     "a deleted group cannot be restored" if op == "delete" else None)


async def _into_folder(target: str | None, **items: list[str] | None) -> Any:
    clean_id(target, "folder_id")
    return await client().change("POST", f"/folders/{target}", {k: list(v) for k, v in items.items() if v})


@mcp.tool(description=("Folders. create: name, parent_id (empty = top folder). rename: folder_id and name. move: folder_id into "
                       "parent_id. put: move playlist_ids and/or layout_ids into folder_id. delete: folder_id (cannot be undone)."))
async def connect_folder(op: str, name: str | None = None, folder_id: str | None = None, parent_id: str | None = None,
                         playlist_ids: list[str] | None = None, layout_ids: list[str] | None = None,
                         confirm_token: str | None = None) -> dict:
    c = client()
    if op == "create":
        if not name:
            raise ToolError("name")
        parent_id = parent_id or await c.root_folder_id()  # Connect requires a parent
        fn = lambda: c.change("POST", "/folders", {"name": name, "parent": parent_id})
    elif op == "rename":
        clean_id(folder_id, "folder_id")
        if not name:
            raise ToolError("name")
        fn = lambda: c.change("PATCH", f"/folders/{folder_id}", {"name": name})
    elif op == "move":
        clean_id(folder_id, "folder_id")
        fn = lambda: _into_folder(parent_id, folders=[folder_id])
    elif op == "put":
        for i in (playlist_ids or []) + (layout_ids or []):
            clean_id(i, "playlist_ids/layout_ids")
        fn = lambda: _into_folder(folder_id, playlists=playlist_ids, layouts=layout_ids)
    elif op == "delete":
        clean_id(folder_id, "folder_id")
        fn = lambda: c.change("POST", "/folders/delete", {"folderIds": [folder_id]})
    else:
        raise ToolError("op: create, rename, move, put or delete")
    a = {"op": op, "name": name, "folder_id": folder_id, "parent_id": parent_id,
         "playlist_ids": playlist_ids, "layout_ids": layout_ids}
    return await _do("connect_folder", a, confirm_token, f"folder {op}: {name or folder_id} (parent {parent_id or '-'})", fn,
                     "a deleted folder cannot be restored; check first what is in it" if op == "delete" else None)


@mcp.tool(description=("Upload an image, video or audio file to the media library, into a folder. Source: source_url (https) or "
                       "data_base64 with filename. Afterwards check in connect_media that its state becomes READY."))
async def connect_media_upload(folder_id: str | None = None, source_url: str | None = None, data_base64: str | None = None,
                               filename: str | None = None, confirm_token: str | None = None) -> dict:
    if folder_id:
        clean_id(folder_id, "folder_id")
    a = {"folder_id": folder_id, "source_url": source_url, "filename": filename,
         "data_sha256": hashlib.sha256(data_base64.encode()).hexdigest() if data_base64 else None}

    async def fn():
        blob, name = await fetch_source(source_url, data_base64, filename)
        return await client().upload_media(blob, name, folder_id or "")
    return await _do("connect_media_upload", a, confirm_token,
                     f"upload {filename or source_url or 'file'} into folder {folder_id or 'top level'}", fn)


@mcp.tool(description="Rename, move (folder) or delete media items.")
async def connect_media_change(op: str, media_ids: list[str], name: str | None = None, folder_id: str | None = None,
                               confirm_token: str | None = None) -> dict:
    c = client()
    for i in media_ids:
        clean_id(i, "media_ids")
    if op == "rename":
        if len(media_ids) != 1 or not name:
            raise ToolError("rename: one media id and a name")
        fn = lambda: c.change("PATCH", f"/assets/{media_ids[0]}", {"name": name})
    elif op == "move":
        fn = lambda: _into_folder(folder_id, media=media_ids)
    elif op == "delete":
        async def fn():
            return [await c.change("DELETE", f"/assets/{i}?service=media") for i in media_ids]
    else:
        raise ToolError("op: rename, move or delete")
    return await _do("connect_media_change", {"op": op, "media_ids": media_ids, "name": name, "folder_id": folder_id},
                     confirm_token, f"media {op}: {', '.join(media_ids)}", fn,
                     "deleted media cannot be restored; playlists that use it lose the slide" if op == "delete" else None)


@mcp.tool(description=("Playlists. create: name and folder_id (empty = top folder). set: name, slides (list of {id: media id, "
                       "duration: seconds, mute: bool, transition}) and optional bgm. rename. delete: playlist_id."))
async def connect_playlist(op: str, playlist_id: str | None = None, name: str | None = None, folder_id: str | None = None,
                           slides: list[dict] | None = None, bgm: dict | list | None = None,
                           confirm_token: str | None = None) -> dict:
    c = client()
    if op == "create":
        if not name:
            raise ToolError("name")
        folder_id = folder_id or await c.root_folder_id()  # a new playlist needs a folder id
        fn = lambda: c.change("POST", "/playlists", {"folderId": folder_id, "name": name})
    elif op == "set":
        clean_id(playlist_id, "playlist_id")
        cur = next((p for p in rows(await c.get("/playlists")) if p.get("id") == playlist_id), None)
        if not cur:
            raise ToolError("no playlist with that id")
        src = slides if slides is not None else [{**x, "id": (x.get("asset") or {}).get("id") or x.get("id")}
                                                  for x in cur.get("contents") or []]
        contents = [{"id": clean_id(x.get("id"), "slide id"), "mute": bool(x.get("mute", True)),
                     "duration": int(x.get("duration", 10)), "transition": x["transition"] if isinstance(x.get("transition"), int) else -1} for x in src]
        music = bgm if bgm is not None else cur.get("bgm")
        music = music.get("id") if isinstance(music, dict) else music  # Connect wants the media id, as its app sends
        body = {"name": name or cur.get("name"), "bgm": music or None, "contents": contents}
        fn = lambda: c.change("PUT", f"/playlists/{playlist_id}", body)
    elif op == "rename":
        clean_id(playlist_id)
        fn = lambda: c.change("PATCH", f"/playlists/{playlist_id}", {"name": name})
    elif op == "delete":
        clean_id(playlist_id)
        fn = lambda: c.change("DELETE", f"/playlists/{playlist_id}")
    else:
        raise ToolError("op: create, set, rename or delete")
    a = {"op": op, "playlist_id": playlist_id, "name": name, "folder_id": folder_id, "slides": slides, "bgm": bgm}
    return await _do("connect_playlist", a, confirm_token, f"playlist {op}: {name or playlist_id} ({len(slides or [])} slides given)",
                     fn, "screens that play this playlist go to their fallback" if op == "delete" else None)


@mcp.tool(description=("Layouts. get: full JSON of one layout. copy: duplicate layout_id as new_name in folder_id. save: replace "
                       "layout_id with the given layout JSON (start from get). rename, delete."))
async def connect_layout(op: str, layout_id: str | None = None, layout: dict | None = None, new_name: str | None = None,
                         folder_id: str | None = None, confirm_token: str | None = None) -> dict:
    c = client()
    skip = ("id", "createdAt", "updatedAt", "thumbnail", "usage", "digest", "isAvailable")

    async def one() -> dict:
        clean_id(layout_id, "layout_id")
        lay = next((x for x in rows(await c.get("/layouts")) if x.get("id") == layout_id), None)
        if not lay:
            raise ToolError("no layout with that id")
        return lay

    if op == "get":
        return await one()
    if op == "copy":
        src = await one()
        data = {k: v for k, v in src.items() if k not in skip}
        holder = "metadata" if "metadata" in data else None
        page = dict(((data.get(holder) or {}) if holder else data).get("page") or {})
        page["layout"] = new_name or f"{page.get('layout', 'layout')} copy"
        data = {"page": page, "folderId": folder_id if folder_id is not None else src.get("folder") or src.get("folderId")}
        raw, h = c.layout_form(data)
        fn = lambda: c.change("POST", "/layouts", data=raw, headers=h)
    elif op == "save":
        await one()
        if not isinstance(layout, dict):
            raise ToolError("layout: the full layout JSON (start from op=get)")
        raw, h = c.layout_form({k: v for k, v in layout.items() if k not in skip})
        fn = lambda: c.change("PUT", f"/layouts/{layout_id}", data=raw, headers=h)
    elif op == "rename":
        await one()
        fn = lambda: c.change("PATCH", f"/layouts/{layout_id}", {"page": {"layout": new_name}})
    elif op == "delete":
        await one()
        fn = lambda: c.change("DELETE", f"/layouts/{layout_id}")
    else:
        raise ToolError("op: get, copy, save, rename or delete")
    a = {"op": op, "layout_id": layout_id, "new_name": new_name, "folder_id": folder_id,
         "layout_sha256": hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest() if layout else None}
    return await _do("connect_layout", a, confirm_token, f"layout {op}: {new_name or layout_id}", fn,
                     "the thumbnail in Connect updates when the layout is next opened in the editor" if op in ("copy", "save") else None)


@mcp.tool(description="Upload a font for layouts (.ttf, .otf, .woff, .woff2) from source_url or data_base64, or delete one (font_id).")
async def connect_font(op: str, source_url: str | None = None, data_base64: str | None = None, filename: str | None = None,
                       font_id: str | None = None, confirm_token: str | None = None) -> dict:
    if op == "upload":
        async def fn():
            blob, name = await fetch_source(source_url, data_base64, filename)
            return await client().upload_font(blob, name)
        what = f"upload font {filename or source_url}"
    elif op == "delete":
        clean_id(font_id, "font_id")
        fn = lambda: client().change("DELETE", f"/layouts/fonts/{font_id}")
        what = f"delete font {font_id}"
    else:
        raise ToolError("op: upload or delete")
    a = {"op": op, "source_url": source_url, "filename": filename, "font_id": font_id,
         "data_sha256": hashlib.sha256(data_base64.encode()).hexdigest() if data_base64 else None}
    return await _do("connect_font", a, confirm_token, what, fn)


@mcp.tool(description=("Automations. create/update: the full automation as Connect stores it ({name, icon, enabled, events: "
                       "{schedules: [...]}, actions: {devices: [{device, shadow, options}]}}); start from connect_automations. "
                       "Always include display and playlistId (or layoutId) in each shadow. run: start it now. delete. "
                       "force=true overrides a conflict Connect reports."))
async def connect_automation(op: str, automation_id: str | None = None, automation: dict | None = None, force: bool = False,
                             confirm_token: str | None = None) -> dict:
    c = client()
    q = "?force=true" if force else "?force=false"
    if op in ("create", "update"):
        if not isinstance(automation, dict):
            raise ToolError("automation: the full automation object")
        for dev in ((automation.get("actions") or {}).get("devices") or []):
            sh = dev.get("shadow") or {}
            if "display" not in sh:
                raise ToolError("every shadow needs 'display' (true/false): without it Connect drops the whole shadow")
    if op == "create":
        fn = lambda: c.change("POST", f"/automation{q}", automation)
    elif op == "update":
        clean_id(automation_id)
        fn = lambda: c.change("PUT", f"/automation/{automation_id}{q}", automation)
    elif op == "run":
        clean_id(automation_id)
        fn = lambda: c.run_automation(automation_id)
    elif op == "delete":
        clean_id(automation_id)
        fn = lambda: c.change("DELETE", f"/automation/{automation_id}")
    else:
        raise ToolError("op: create, update, run or delete")
    a = {"op": op, "automation_id": automation_id, "automation": automation, "force": force}
    return await _do("connect_automation", a, confirm_token, f"automation {op}: {(automation or {}).get('name') or automation_id}",
                     fn, "this changes what the screens show; screens that are offline now miss it" if op == "run" else None)


@mcp.tool(description=("Show a playlist or layout on screens (device_ids, or all screens of group_id) for an event: from start_date "
                       "(YYYY-MM-DD) to end_date at hour:minute, every day in that range. Makes one automation 'Event: <name>'; "
                       "give back_playlist_id to also make one that puts the standing playlist back the day after end_date."))
async def connect_schedule_event(name: str, start_date: str, end_date: str, hour: int = 8, minute: int = 0,
                                 playlist_id: str | None = None, layout_id: str | None = None,
                                 device_ids: list[str] | None = None, group_id: str | None = None,
                                 back_playlist_id: str | None = None, confirm_token: str | None = None) -> dict:
    c = client()
    if bool(playlist_id) == bool(layout_id):
        raise ToolError("give playlist_id or layout_id")
    for d in (start_date, end_date):
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            raise ToolError("dates as YYYY-MM-DD")
    if not (0 <= int(hour) < 24 and 0 <= int(minute) < 60):
        raise ToolError("hour 0-23, minute 0-59")
    known = {d.get("id") for d in rows(await c.get("/devices?shadow=true"))}
    if group_id:
        g = next((x for x in rows(await c.get("/groups")) if x.get("id") == group_id), None)
        if not g:
            raise ToolError("no group with that id")
        targets = members_of(rows(await c.get("/devices?shadow=true")), group_id)  # groups do not list members
    else:
        targets = device_ids or []
    if not targets:
        raise ToolError("no screens: give device_ids or a group with screens")
    for t in targets:
        if t not in known:
            raise ToolError(f"screen {t} not found")

    def auto(nm: str, pid: str | None, lid: str | None, day_from: str, day_to: str) -> dict:
        shadow = {"mode": "digitalSignage", "display": True,
                  **({"subMode": "playlist", "playlistId": pid} if pid else {"subMode": "layout", "layoutId": lid})}
        return {"name": nm, "icon": "default", "enabled": True,
                "events": {"schedules": [{"hour": int(hour), "minute": int(minute), "dayOfWeek": "0,1,2,3,4,5,6",
                                          "notBefore": f"{day_from} 00:00:00", "notAfter": f"{day_to} 23:59:59"}]},
                "actions": {"devices": [{"device": t, "shadow": shadow, "options": {}} for t in targets]}}

    plan = [auto(f"Event: {name}", playlist_id, layout_id, start_date, end_date)]
    if back_playlist_id:
        nxt = date.fromordinal(date.fromisoformat(end_date).toordinal() + 1).isoformat()
        plan.append(auto(f"Event: {name} (back)", back_playlist_id, None, nxt, nxt))
    a = {"name": name, "start": start_date, "end": end_date, "hour": hour, "minute": minute, "playlist_id": playlist_id,
         "layout_id": layout_id, "targets": targets, "back_playlist_id": back_playlist_id}
    p = gate("connect_schedule_event", a, confirm_token, {"automations": plan},
             "Connect reports a conflict with an existing automation as an error; nothing is overridden. "
             "Screens that are offline at the scheduled time miss the change.")
    if p:
        return p
    made = []
    try:
        for x in plan:
            made.append(await c.change("POST", "/automation?force=false", x))
    except ConnectError as err:
        change_log("connect_schedule_event", a, f"failed after {len(made)} of {len(plan)}: {str(err)[:200]}")
        raise ToolError(str(err)) from err
    change_log("connect_schedule_event", a, "ok")
    return {"done": True, "automations": made}


@mcp.tool(description=("Any call on the Connect API (path below /proxy/connect/api/v2, e.g. '/configs/info'). GET runs at once; "
                       "every other method returns a preview first and needs the person's yes."))
async def connect_api(method: str, path: str, body: dict | list | None = None, confirm_token: str | None = None) -> dict:
    m = method.upper()
    if m not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise ToolError("method: GET, POST, PUT, PATCH or DELETE")
    if not PATH_RE.match(path or "") or ".." in path:
        raise ToolError("path below /proxy/connect/api/v2, e.g. /devices")
    c = client()
    if m == "GET":
        try:
            st, d, _ = await c.request("GET", path)
        except ConnectError as err:
            raise ToolError(str(err)) from err
        return {"status": st, "result": redact(d)}
    return await _do("connect_api", {"method": m, "path": path, "body": body}, confirm_token, f"{m} {path}",
                     lambda: c.change(m, path, body), "DELETE cannot be undone" if m == "DELETE" else None)


@mcp.tool(description="The last changes made through this server (when, what, outcome), newest first.")
async def recent_changes(limit: int = 20) -> list[dict]:
    if not CHANGES.exists():
        return []
    rs = [json.loads(line) for line in CHANGES.read_text().splitlines() if line.strip()]
    return rs[::-1][: max(1, min(int(limit), 200))]


# ---------- run ----------
class _BearerAuth:
    """Tiny ASGI wrapper: every HTTP request needs Authorization: Bearer <UNIFI_CONNECT_MCP_TOKEN>."""

    def __init__(self, app, token: str) -> None:
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            auth = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(auth, b"Bearer " + self.token):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


def main() -> None:
    ap = argparse.ArgumentParser(prog="unifi-connect-mcp", description="MCP server for UniFi Connect (unofficial)")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio (needs UNIFI_CONNECT_MCP_TOKEN)")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP bind address (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--version", action="version", version=__version__)
    opts = ap.parse_args()
    if not opts.http:
        mcp.run()
        return
    token = _env("UNIFI_CONNECT_MCP_TOKEN")
    if not token or len(token) < 24:
        raise SystemExit("--http needs UNIFI_CONNECT_MCP_TOKEN (at least 24 characters)")
    import uvicorn
    uvicorn.run(_BearerAuth(mcp.streamable_http_app(host=opts.host), token), host=opts.host, port=opts.port)


if __name__ == "__main__":
    main()
