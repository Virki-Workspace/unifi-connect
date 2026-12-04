"""Async client for the UniFi Connect API on a UniFi OS console.

Unofficial. Not affiliated with or endorsed by Ubiquiti Inc. The Connect API is
not documented or supported by Ubiquiti and can change with any Connect update.
See docs/API.md in this repository for what is known and what has been verified.

This package has no Home Assistant imports, so the Home Assistant integration
and the MCP server share it. It needs only aiohttp.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import secrets
import re
import time
from datetime import date, datetime, timedelta, tzinfo
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, urlparse

import aiohttp

__all__ = [
    "ConnectClient",
    "ConnectError",
    "ConnectAuthError",
    "ConnectRefused",
    "ConnectUnknownOutcome",
    "rows",
    "supported_actions",
    "action_schemas",
    "content_of",
    "pick_thumbnails",
    "screen_is_portrait",
    "redact",
    "SAFE_INFO_KEYS",
    "members_of",
    "schedule_runs",
    "automation_runs",
    "event_automation",
    "slides_of",
    "new_slide",
    "change_slide",
    "set_image_durations",
    "playlist_body",
    "assets_of",
    "is_video",
    "is_audio",
    "clip_seconds",
    "change_automation",
    "content_shadow",
    "day_numbers",
    "day_names",
    "WEEKDAYS",
    "TRANSITION_NONE",
]
__version__ = "0.4.3"

_LOGGER = logging.getLogger(__name__)

API = "/proxy/connect/api/v2"
LOGIN = "/api/auth/login"
SESSION_MAX_AGE = 3000  # seconds; log in again before the UniFi OS session runs out

MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".bmp": "image/bmp", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".wav": "audio/wav", ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff",
    ".woff2": "font/woff2",
}
FONT_SUFFIXES = (".ttf", ".otf", ".woff", ".woff2")


class ConnectError(Exception):
    """Something went wrong talking to UniFi Connect."""


class ConnectAuthError(ConnectError):
    """The console refused the login (wrong account, or no rights on Connect)."""


class ConnectRefused(ConnectError):
    """Connect answered 4xx: the request was refused and nothing changed."""

    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(f"Connect refused this ({status}): {str(detail)[:400]}")
        self.status, self.detail = status, detail


class ConnectUnknownOutcome(ConnectError):
    """Connect answered 5xx or timed out during a change: read the state before trying again."""


def rows(data: Any) -> list:
    """Return the list inside a Connect answer ({data: [...]}, {items: [...]} or a bare list)."""
    if isinstance(data, dict):
        for key in ("data", "items", "result"):
            if isinstance(data.get(key), list):
                return data[key]
        if isinstance(data.get("data"), dict):
            return [data["data"]]
    if isinstance(data, list):
        return data
    return [data] if data else []


def supported_actions(device: dict) -> dict[str, dict]:
    """Map action name -> action object ({id, name, ...}) for one device.

    The device's own ``type.supportedActions`` comes first: on the consoles we
    tested, those ids are the ones Connect accepts. ``type.category.supportedActions``
    only fills in names that are missing there. Nothing is hard-coded, so a
    firmware update that changes the ids keeps working.
    """
    out: dict[str, dict] = {}
    typ = device.get("type") or {}
    category = typ.get("category") or {}
    for source in (category.get("supportedActions") or [], typ.get("supportedActions") or []):
        for action in source:
            if isinstance(action, dict) and action.get("name"):
                out[action["name"]] = action  # the type-level list is read last and wins
    return out


def action_schemas(groups: list[dict]) -> dict[str, dict]:
    """Map action name -> JSON schema of its arguments, as the groups report them.

    Screens report their actions without argument schemas; groups report the same actions with a full JSON schema
    (property names, types and allowed values). This is the most reliable source for argument keys.
    """
    out: dict[str, dict] = {}
    for g in groups:
        for a in g.get("supportedActions") or []:
            if isinstance(a, dict) and a.get("name") and isinstance(a.get("args"), dict):
                out.setdefault(a["name"], a["args"])
    return out


def screen_is_portrait(device: dict) -> bool:
    return str((device.get("shadow") or {}).get("rotate") or "").startswith("portrait")


def pick_thumbnails(thumbnails: list[dict], device: dict) -> list[dict]:
    """Thumbnails in the order that best shows what this screen displays.

    Connect keeps a plain thumbnail (no ``pixelSize``, the asset's own shape) and, per screen shape it was shown on,
    rendered ones such as ``800x1280`` with ``screenFit`` fit or fill. Prefer a rendered one that matches the
    screen's orientation and fit; otherwise the plain one, which keeps the asset's own shape.
    """
    portrait = screen_is_portrait(device)
    fit = (device.get("shadow") or {}).get("signageScreenFit")

    def score(t: dict) -> tuple:
        size = str(t.get("pixelSize") or "")
        if "x" in size:
            try:
                w, h = (int(v) for v in size.split("x", 1))
            except ValueError:
                return (3, 0)
            if (h > w) == portrait:
                return (0 if t.get("screenFit") == fit else 1, 0)
            return (4, 0)  # rendered for the other orientation: last resort
        return (2, 0)  # the plain thumbnail
    return sorted((t for t in thumbnails if t.get("path")), key=score)


def content_of(device: dict) -> tuple[str | None, str | None]:
    """Return (kind, id) of what a screen is set to show: ('playlist', id), ('layout', id) or (None, None)."""
    shadow = device.get("shadow") or {}
    sub = shadow.get("subMode")
    if sub == "layout" and shadow.get("layoutId"):
        return "layout", shadow["layoutId"]
    if shadow.get("playlistId") and sub in (None, "", "playlist"):
        return "playlist", shadow["playlistId"]
    if shadow.get("layoutId"):
        return "layout", shadow["layoutId"]
    return None, None


# ---------- secrets ----------
# configs/info also holds secrets (the password screens use to adopt, payment settings). Keep only what is needed.
SAFE_INFO_KEYS = ("consoleName", "connectBackend", "connectFrontend", "timezone", "hardware", "ucore", "release",
                  "assets", "media", "folder", "schedules", "groups")
_SECRET_KEY = re.compile(r"password|secret|token|worldpay|apikey|api_key", re.I)


def redact(value: Any) -> Any:
    """A copy without keys that look like secrets (any depth). Use it on everything shown to people or AI."""
    if isinstance(value, dict):
        return {k: ("***" if _SECRET_KEY.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


# ---------- groups ----------
def members_of(devices: list[dict] | dict, group_id: str) -> list[str]:
    """Screens in a group. GET groups does not list them; every device lists its own groups[].

    PUT groups/{id}/devices REPLACES the member list, so always start from this full list.
    """
    items = devices.values() if isinstance(devices, dict) else devices
    return [d["id"] for d in items if d.get("id") and any(
        (g.get("id") if isinstance(g, dict) else g) == group_id for g in d.get("groups") or [])]


# ---------- schedules ----------
def _day(value: Any) -> date | None:
    """notBefore / notAfter come as 'YYYY-MM-DD HH:MM:SS' (seen) or 'YYYY-MM-DD'."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def _days_of_week(value: Any) -> set[int] | None:
    """Connect's dayOfWeek, e.g. '0,1,2,3,4,5,6', as Python weekdays (Monday 0).

    Connect counts like cron, 0 = Sunday: its web app passes dayOfWeek straight to its calendar's daysOfWeek
    (FullCalendar, 0 = Sunday). A schedule with notBefore and notAfter and days repeats between those dates;
    repeatFor 1 marks a one-off on the notBefore day.
    """
    if value in (None, ""):
        return None
    out = set()
    for part in str(value).split(","):
        part = part.strip()
        if part.isdigit():
            out.add((int(part) + 6) % 7)
    return out


def schedule_runs(schedule: dict, start: datetime, end: datetime, tz: tzinfo) -> list[datetime]:
    """The moments (aware, in the console's time zone) a schedule fires between start and end.

    A schedule is a switch moment: hour and minute, optional days (dayOfWeek) and an optional date range
    (notBefore / notAfter). One-off events have no dayOfWeek and a one-day range.
    """
    try:
        hour, minute = int(schedule.get("hour", 0)), int(schedule.get("minute", 0))
    except (TypeError, ValueError):
        return []
    first, last = _day(schedule.get("notBefore")), _day(schedule.get("notAfter"))
    days = _days_of_week(schedule.get("dayOfWeek"))
    out = []
    day = start.astimezone(tz).date() - timedelta(days=1)
    stop = end.astimezone(tz).date()
    while day <= stop:
        if (first is None or day >= first) and (last is None or day <= last) and (days is None or day.weekday() in days):
            at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            if start <= at < end:
                out.append(at)
        day += timedelta(days=1)
    return out


def automation_runs(automations: list[dict] | dict, start: datetime, end: datetime, tz: tzinfo, *,
                    device_id: str | None = None, include_disabled: bool = False) -> list[dict]:
    """Every scheduled run between start and end, sorted: {at, automation, name, enabled, devices: [{device, shadow}]}.

    Automations without schedules are manual only and do not appear. With device_id, only runs that touch that screen.
    """
    items = automations.values() if isinstance(automations, dict) else automations
    out = []
    for a in items:
        if not a.get("enabled", True) and not include_disabled:
            continue
        targets = [x for x in ((a.get("actions") or {}).get("devices") or []) if isinstance(x, dict)]
        if device_id:
            targets = [x for x in targets if x.get("device") == device_id]
            if not targets:
                continue
        for sch in ((a.get("events") or {}).get("schedules") or []):
            for at in schedule_runs(sch, start, end, tz):
                out.append({"at": at, "automation": a.get("id"), "name": a.get("name"), "enabled": a.get("enabled", True),
                            "devices": [{"device": x.get("device"), "shadow": x.get("shadow") or {}} for x in targets]})
    out.sort(key=lambda r: (r["at"], r["name"] or ""))
    return out


class ConnectClient:
    """One UniFi OS console with the Connect application.

    Log in with a local UniFi OS account that has rights on Connect only.
    ``verify_ssl`` is off by default because consoles ship a self-signed certificate.
    """

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        *,
        session: aiohttp.ClientSession | None = None,
        verify_ssl: bool = False,
        timeout: float = 30,
    ) -> None:
        host = host.strip().rstrip("/")
        if "://" in host:
            host = urlparse(host).netloc
        self.host = host
        self._username, self._password = username, password
        self._own_session = session is None
        self._session = session
        self._ssl: bool | None = None if verify_ssl else False
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._csrf: str | None = None
        self._login_at = 0.0
        self._lock = asyncio.Lock()

    # ---------- session ----------
    async def __aenter__(self) -> "ConnectClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def close(self) -> None:
        if self._own_session and self._session is not None:
            await self._session.close()
            self._session = None

    def _http(self) -> aiohttp.ClientSession:
        if self._session is None:
            # unsafe=True: the console is usually reached by IP address, and cookies must still be kept
            self._session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
        return self._session

    @property
    def base_url(self) -> str:
        return f"https://{self.host}"

    def device_page(self, device_id: str) -> str:
        """The page of one device in the Connect web app on this console."""
        return f"{self.base_url}/connect/devices/all/{device_id}"

    async def login(self) -> None:
        body = {"username": self._username, "password": self._password, "token": "", "rememberMe": False}
        try:
            async with self._http().post(
                self.base_url + LOGIN, json=body, ssl=self._ssl, timeout=self._timeout,
                headers={"Accept": "application/json"},
            ) as resp:
                if resp.status in (401, 403):
                    raise ConnectAuthError("the console refused this account")
                if resp.status >= 400:
                    raise ConnectError(f"login answered {resp.status}")
                self._csrf = resp.headers.get("X-Updated-Csrf-Token") or resp.headers.get("X-Csrf-Token")
                self._login_at = time.monotonic()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise ConnectError(f"cannot reach the console: {type(err).__name__}") from err

    async def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        _again: bool = True,
    ) -> tuple[int, Any, dict[str, str]]:
        """Call ``path`` below /proxy/connect/api/v2. Returns (status, parsed body, headers); never raises on 4xx/5xx."""
        async with self._lock:
            if not self._csrf or time.monotonic() - self._login_at > SESSION_MAX_AGE:
                await self.login()
        h = {"Accept": "application/json", "X-Csrf-Token": self._csrf or "", **(headers or {})}
        to = aiohttp.ClientTimeout(total=timeout) if timeout else self._timeout
        try:
            async with self._http().request(
                method, self.base_url + API + path, json=json_body, data=data, headers=h, ssl=self._ssl, timeout=to,
            ) as resp:
                new = resp.headers.get("X-Updated-Csrf-Token")
                if new:
                    self._csrf = new
                raw = await resp.read()
                if resp.status == 401 and _again:
                    self._csrf = None
                    return await self.request(method, path, json_body=json_body, data=data, headers=headers,
                                              timeout=timeout, _again=False)
                ctype = resp.headers.get("Content-Type", "")
                if raw and "json" in ctype:
                    try:
                        body: Any = json.loads(raw)
                    except ValueError:
                        body = {"text": raw[:600].decode(errors="replace")}
                elif raw and resp.status >= 400:
                    body = {"text": raw[:600].decode(errors="replace")}
                elif raw:
                    body = {"bytes": len(raw)}
                else:
                    body = None
                return resp.status, body, dict(resp.headers)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            if method == "GET":
                raise ConnectError(f"{method} {path}: {type(err).__name__}") from err
            raise ConnectUnknownOutcome(
                f"{method} {path}: {type(err).__name__}. The outcome is unknown: read the current state before trying again."
            ) from err

    async def get(self, path: str) -> Any:
        status, body, _ = await self.request("GET", path)
        if status >= 400:
            raise ConnectRefused(status, body)
        return body

    async def change(self, method: str, path: str, json_body: Any = None, *, data: bytes | None = None,
                     headers: dict[str, str] | None = None, timeout: float | None = None) -> Any:
        status, body, _ = await self.request(method, path, json_body=json_body, data=data, headers=headers, timeout=timeout)
        if status >= 500:
            raise ConnectUnknownOutcome(f"Connect answered {status} during a change; read the state before trying again: {str(body)[:300]}")
        if status >= 400:
            raise ConnectRefused(status, body)
        return body

    async def download(self, path: str) -> tuple[bytes, str]:
        """Fetch a file (for example a thumbnail). ``path`` may start with /api/v2 as Connect gives it."""
        if path.startswith("/api/v2"):
            path = path[len("/api/v2"):]
        async with self._lock:
            if not self._csrf or time.monotonic() - self._login_at > SESSION_MAX_AGE:
                await self.login()
        async with self._http().get(self.base_url + API + path, ssl=self._ssl, timeout=self._timeout,
                                    headers={"X-Csrf-Token": self._csrf or ""}) as resp:
            if resp.status >= 400:
                raise ConnectRefused(resp.status, "download")
            return await resp.read(), resp.headers.get("Content-Type", "application/octet-stream")

    @contextlib.asynccontextmanager
    async def open_file(self, path: str, headers: dict[str, str] | None = None):
        """Stream a file (media, thumbnail) without reading it all into memory. Yields the aiohttp response."""
        if path.startswith("/api/v2"):
            path = path[len("/api/v2"):]
        async with self._lock:
            if not self._csrf or time.monotonic() - self._login_at > SESSION_MAX_AGE:
                await self.login()
        async with self._http().get(self.base_url + API + path, ssl=self._ssl,
                                    timeout=aiohttp.ClientTimeout(total=None, sock_read=60),
                                    headers={"X-Csrf-Token": self._csrf or "", **(headers or {})}) as resp:
            if resp.status >= 400:
                raise ConnectRefused(resp.status, "download")
            yield resp

    # ---------- reading ----------
    async def info(self) -> dict:
        """Console name, versions, time zone and limits. Secrets in configs/info are left out."""
        d = await self.get("/configs/info")
        d = d.get("data", d) if isinstance(d, dict) else {}
        return {k: d[k] for k in SAFE_INFO_KEYS if k in d}

    async def devices(self) -> list[dict]:
        return rows(await self.get("/devices?shadow=true"))

    async def groups(self) -> list[dict]:
        return rows(await self.get("/groups"))

    async def folders(self) -> list[dict]:
        return rows(await self.get("/folders"))

    async def media(self) -> list[dict]:
        return rows(await self.get("/assets/media"))

    async def playlists(self) -> list[dict]:
        return rows(await self.get("/playlists"))

    async def layouts(self) -> list[dict]:
        return rows(await self.get("/layouts"))

    async def fonts(self) -> list[dict]:
        return rows(await self.get("/layouts/fonts"))

    async def automations(self) -> list[dict]:
        return rows(await self.get("/automation"))

    async def root_folder_id(self) -> str | None:
        """The top folder (type ROOT, name '/'). New playlists and folders need a folder id."""
        return next((f.get("id") for f in await self.folders() if f.get("type") == "ROOT"), None)

    # ---------- screens ----------
    async def device_action(self, device: dict, action: str, args: dict | None = None) -> Any:
        """Run a named action on one screen, with the id Connect advertises for that screen."""
        act = supported_actions(device).get(action)
        if not act:
            raise ConnectError(f"{device.get('name') or device.get('id')} does not support '{action}'")
        body = {"id": act.get("id"), "name": action}
        if args:
            body["args"] = args
        return await self.change("PATCH", f"/devices/{device['id']}/status", body)

    async def group_action(self, group: dict, action: str, args: dict | None = None) -> Any:
        """Run a named action on every screen of a group.

        Use the group's own ``supportedActions``: a group action has a different id than the same action on one
        screen, and the group also gives the JSON schema of the arguments.
        """
        act = next((a for a in group.get("supportedActions") or [] if a.get("name") == action), None)
        if not act:
            raise ConnectError(f"group {group.get('name') or group.get('id')} does not support '{action}'")
        body = {"id": act.get("id"), "name": action}
        if args:
            body["args"] = args
        return await self.change("PATCH", f"/devices/status?group={quote(group['id'])}", body)

    async def set_group_devices(self, group_id: str, device_ids: list[str]) -> Any:
        """Set the FULL member list of a group (Connect replaces it). Build it with members_of() first."""
        return await self.change("PUT", f"/groups/{quote(group_id)}/devices",
                                 {"devices": list(dict.fromkeys(device_ids)), "zones": [], "keypads": []})

    async def create_group(self, name: str) -> Any:
        return await self.change("POST", "/groups", {"name": name, "logo": None, "classifications": ["Displays"],
                                                     "type": "LOCATION"})

    async def update_device(self, device_id: str, fields: dict) -> Any:
        return await self.change("PUT", f"/devices/{device_id}", fields)

    # ---------- content ----------
    async def thumbnail_for(self, device: dict, playlists: list[dict] | None = None,
                            layouts: list[dict] | None = None) -> tuple[bytes, str] | None:
        """A picture of the content a screen is set to show (first slide of its playlist).

        This is the assigned content, not a capture of the screen: the API has no screenshot.
        """
        kind, cid = content_of(device)
        if kind == "playlist":
            pl = next((p for p in (playlists if playlists is not None else await self.playlists()) if p.get("id") == cid), None)
            for item in (pl or {}).get("contents") or []:
                asset = item.get("asset") or {}
                for t in pick_thumbnails(asset.get("thumbnails") or [], device):
                    try:
                        return await self.download(t["path"])
                    except ConnectError:
                        continue
                if asset.get("path") and (asset.get("mime") or "").startswith("image/"):
                    return await self.download(asset["path"])
        elif kind == "layout":
            lay = next((x for x in (layouts if layouts is not None else await self.layouts()) if x.get("id") == cid), None)
            thumb = (lay or {}).get("thumbnail")
            path = thumb.get("path") if isinstance(thumb, dict) else thumb if isinstance(thumb, str) else None
            if path:
                return await self.download(path)
        return None

    async def upload_media(self, blob: bytes, filename: str, folder_id: str = "", *,
                           service: str = "media", device_ids: tuple[str, ...] = ()) -> dict:
        """Upload a file as the Connect web app does: TUS 1.0 on /assets."""
        mime = MIME.get(PurePosixPath(filename).suffix.lower())
        if not mime or mime.startswith("font/"):
            raise ConnectError("file type not supported for media (jpg, png, gif, bmp, mp4, mp3, m4a, wav)")
        digest = hashlib.md5(blob).hexdigest()  # Connect asks for an md5 digest; not used for security
        meta = {"filename": filename, "digest": digest, "mime": mime, "service": service,
                "deviceIds": ",".join(device_ids), "folderId": folder_id or ""}
        md = ",".join(f"{k} {base64.b64encode(v.encode()).decode()}" if v else k for k, v in meta.items())
        status, body, hd = await self.request("POST", "/assets", data=b"",
                                              headers={"Tus-Resumable": "1.0.0", "Upload-Length": str(len(blob)),
                                                       "Upload-Metadata": md})
        if status >= 400:
            raise ConnectRefused(status, body)
        loc = hd.get("Location") or hd.get("location")
        if not loc:
            raise ConnectError("Connect gave no upload address")
        path = urlparse(loc).path
        path = path.split("/api/v2", 1)[-1] if "/api/v2" in path else "/assets/upload/" + path.rstrip("/").split("/")[-1]
        offset, size = 0, int(min(5_242_880, max(524_288, len(blob) / 100)))
        file_id = hd.get("x-file-id") or hd.get("X-File-Id")
        while offset < len(blob):
            chunk = blob[offset:offset + size]
            status, body, hd = await self.request(
                "PATCH", path, data=chunk, timeout=300,
                headers={"Tus-Resumable": "1.0.0", "Upload-Offset": str(offset),
                         "Content-Type": "application/offset+octet-stream"})
            if status >= 400:
                raise ConnectError(f"upload stopped at {offset} of {len(blob)} bytes ({status}): {str(body)[:300]}")
            offset = int(hd.get("Upload-Offset") or hd.get("upload-offset") or offset + len(chunk))
            file_id = hd.get("x-file-id") or hd.get("X-File-Id") or file_id
        return {"uploaded": filename, "bytes": len(blob), "file_id": file_id,
                "note": "Connect now checks and converts the file. Check that its state becomes READY, not FAILED."}

    async def upload_font(self, blob: bytes, filename: str) -> Any:
        suffix = PurePosixPath(filename).suffix.lower()
        if suffix not in FONT_SUFFIXES:
            raise ConnectError("font: .ttf, .otf, .woff or .woff2")
        b = secrets.token_hex(12)
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f"Content-Type: {MIME[suffix]}\r\n\r\n").encode() + blob + f"\r\n--{b}--\r\n".encode()
        return await self.change("POST", "/layouts/fonts", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})

    @staticmethod
    def layout_form(data: dict) -> tuple[bytes, dict[str, str]]:
        """Layouts are saved as multipart with one 'data' part holding the JSON."""
        b = secrets.token_hex(12)
        body = f'--{b}\r\nContent-Disposition: form-data; name="data"\r\n\r\n{json.dumps(data)}\r\n--{b}--\r\n'.encode()
        return body, {"Content-Type": f"multipart/form-data; boundary={b}"}

    # ---------- automations ----------
    async def run_automation(self, automation_id: str) -> Any:
        return await self.change("POST", f"/automation/{automation_id}")

    async def create_automation(self, automation: dict, force: bool = False) -> Any:
        """Save a new automation. A clash with another one is refused (AUTOMATION_CONFLICT) unless force."""
        return await self.change("POST", f"/automation?force={'true' if force else 'false'}", automation)

    async def set_automation_enabled(self, automation: dict, enabled: bool) -> Any:
        """PUT needs the whole automation; only 'enabled' changes."""
        body = {k: v for k, v in automation.items() if k not in ("id", "createdAt", "updatedAt")}
        body["enabled"] = bool(enabled)
        return await self.change("PUT", f"/automation/{quote(automation['id'])}?force=false", body)

    async def update_automation(self, automation: dict, force: bool = False) -> Any:
        """Save a changed automation. PUT replaces the whole object, so send it complete (see change_automation)."""
        body = {k: v for k, v in automation.items() if k not in ("id", "createdAt", "updatedAt")}
        return await self.change("PUT", f"/automation/{quote(automation['id'])}?force={'true' if force else 'false'}", body)

    async def delete_automation(self, automation_id: str) -> Any:
        return await self.change("DELETE", f"/automation/{quote(automation_id)}")

    async def automation(self, automation_id: str) -> dict:
        """One automation, read fresh from the console (edits start from this, never from a cache)."""
        hit = next((a for a in await self.automations() if a.get("id") == automation_id), None)
        if not hit:
            raise ConnectError(f"no automation {automation_id}")
        return hit

    # ---------- playlists ----------
    async def playlist(self, playlist_id: str) -> dict:
        """One playlist with its slides, read fresh from the console."""
        hit = next((p for p in await self.playlists() if p.get("id") == playlist_id), None)
        if not hit:
            raise ConnectError(f"no playlist {playlist_id}")
        return hit

    async def save_playlist(self, playlist: dict, slides: list[dict], name: str | None = None, *, bgm: Any = None,
                            change_bgm: bool = False) -> Any:
        """Replace the slides of a playlist (and optionally its name). Background music is kept unless change_bgm."""
        body = playlist_body(playlist, slides, name, bgm) if change_bgm else playlist_body(playlist, slides, name)
        return await self.change("PUT", f"/playlists/{quote(playlist['id'])}", body)

    async def create_playlist(self, name: str, folder_id: str | None = None) -> str:
        """A new, empty playlist. Returns its id. Without folder_id it goes in the top folder."""
        folder_id = folder_id or await self.root_folder_id()
        made = await self.change("POST", "/playlists", {"folderId": folder_id, "name": name})
        pid = _made_id(made)
        if not pid:
            pid = next((p.get("id") for p in await self.playlists() if p.get("name") == name and p.get("folder") == folder_id), None)
        if not pid:
            raise ConnectError("the playlist was made, but Connect did not say its id")
        return pid

    async def rename_playlist(self, playlist_id: str, name: str) -> Any:
        return await self.change("PATCH", f"/playlists/{quote(playlist_id)}", {"name": name})

    async def delete_playlist(self, playlist_id: str) -> Any:
        return await self.change("DELETE", f"/playlists/{quote(playlist_id)}")

    # ---------- folders and media ----------
    async def create_folder(self, name: str, parent_id: str | None = None) -> str:
        parent_id = parent_id or await self.root_folder_id()
        made = await self.change("POST", "/folders", {"name": name, "parent": parent_id})
        fid = _made_id(made)
        if not fid:
            fid = next((f.get("id") for f in await self.folders() if f.get("name") == name), None)
        if not fid:
            raise ConnectError("the folder was made, but Connect did not say its id")
        return fid

    async def rename_folder(self, folder_id: str, name: str) -> Any:
        return await self.change("PATCH", f"/folders/{quote(folder_id)}", {"name": name})

    async def move_to_folder(self, folder_id: str, *, media: list[str] = (), playlists: list[str] = (),
                             layouts: list[str] = (), folders: list[str] = ()) -> Any:
        """Move media, playlists, layouts or folders into a folder."""
        return await self.change("POST", f"/folders/{quote(folder_id)}", {
            "media": list(media), "playlists": list(playlists), "layouts": list(layouts), "folders": list(folders)})

    async def delete_folders(self, folder_ids: list[str]) -> Any:
        return await self.change("POST", "/folders/delete", {"folderIds": list(folder_ids)})

    async def rename_media(self, asset_id: str, name: str) -> Any:
        return await self.change("PATCH", f"/assets/{quote(asset_id)}", {"name": name})

    async def delete_media(self, asset_id: str) -> Any:
        return await self.change("DELETE", f"/assets/{quote(asset_id)}?service=media")

    async def wait_for_media(self, filename: str, *, tries: int = 60, pause: float = 3.0) -> dict:
        """After an upload: wait until Connect has checked the file. Returns the media item; raises when it FAILED."""
        for _ in range(tries):
            hit = [m for m in await self.media() if m.get("name") == filename]
            hit.sort(key=lambda m: m.get("createdAt") or 0, reverse=True)
            m = hit[0] if hit else None
            if m and (m.get("state") == "FAILED" or (m.get("metadata") or {}).get("failure")):
                raise ConnectError(f"Connect could not use {filename}: {(m.get('metadata') or {}).get('failure') or 'FAILED'}")
            if m and (m.get("isAvailable") or m.get("state") == "READY"):
                return m
            await asyncio.sleep(pause)
        raise ConnectError(f"{filename} is uploaded, but Connect is still converting it; look again later")



def event_automation(name: str, device_ids: list[str], day_from: date, day_to: date, hour: int, minute: int, *,
                     playlist_id: str | None = None, layout_id: str | None = None) -> dict:
    """An automation that puts a playlist or layout on screens at hour:minute on every day from day_from to day_to.

    It always sends 'display' and the content id: without 'display' Connect drops the whole shadow.
    """
    if bool(playlist_id) == bool(layout_id):
        raise ConnectError("give a playlist or a layout")
    if not (0 <= int(hour) < 24 and 0 <= int(minute) < 60):
        raise ConnectError("hour 0-23, minute 0-59")
    if day_to < day_from:
        raise ConnectError("the end date is before the start date")
    shadow = {"display": True, "mode": "digitalSignage",
              **({"subMode": "playlist", "playlistId": playlist_id} if playlist_id else
                 {"subMode": "layout", "layoutId": layout_id})}
    return {"name": name, "icon": "default", "enabled": True,
            "events": {"schedules": [{"hour": int(hour), "minute": int(minute), "dayOfWeek": "0,1,2,3,4,5,6",
                                      "notBefore": f"{day_from.isoformat()} 00:00:00",
                                      "notAfter": f"{day_to.isoformat()} 23:59:59"}]},
            "actions": {"devices": [{"device": i, "shadow": shadow, "options": {}} for i in dict.fromkeys(device_ids)]}}


# ---------- editing playlists ----------
TRANSITION_NONE = -1  # the only transition value seen on a console (all slides); Connect refuses a string here
DEFAULT_SLIDE_SECONDS = 5  # what the Connect app gives a new image slide


def _made_id(answer: Any) -> str | None:
    data = answer.get("data") if isinstance(answer, dict) else None
    return data.get("id") if isinstance(data, dict) else None


def is_audio(asset: dict) -> bool:
    return (asset.get("mime") or "").startswith("audio/") or ((asset.get("type") or {}).get("name") or "").upper() in ("MP3", "M4A", "WAV")


def is_video(asset: dict) -> bool:
    mime = asset.get("mime") or ""
    kind = ((asset.get("type") or {}).get("name") or "").upper()
    return mime.startswith("video/") or kind in ("MP4", "MOV", "WEBM")


def clip_seconds(asset: dict) -> int | None:
    """How long a video clip lasts (Connect plays a video slide for exactly that long)."""
    sec = (asset.get("metadata") or {}).get("duration")
    try:
        return max(1, round(float(sec))) if sec else None
    except (TypeError, ValueError):
        return None


def slides_of(playlist: dict) -> list[dict]:
    """The slides of a playlist as Connect wants them back in a PUT: the media id, not the slide's own id.

    Everything a slide has (duration, mute, transition) is kept as it is.
    """
    out = []
    for c in playlist.get("contents") or []:
        asset = c.get("asset") or {}
        mid = asset.get("id") or c.get("assetId")
        if not mid:
            raise ConnectError("a slide without a media id; read the playlist again")
        out.append({"id": mid, "mute": bool(c.get("mute", True)), "duration": int(c.get("duration") or DEFAULT_SLIDE_SECONDS),
                    "transition": c.get("transition", TRANSITION_NONE) if isinstance(c.get("transition"), int) else TRANSITION_NONE})
    return out


def new_slide(asset: dict, duration: int | None = None, mute: bool | None = None) -> dict:
    """A slide for a media item. A video plays as long as the clip; images get duration or the app's default."""
    if asset.get("state") == "FAILED":
        raise ConnectError(f"{asset.get('name')} failed in Connect and never plays; upload it again")
    if is_audio(asset):
        raise ConnectError(f"{asset.get('name')} is sound only; use it as background music, not as a slide")
    if is_video(asset):
        secs = clip_seconds(asset) or int(duration or DEFAULT_SLIDE_SECONDS)
    else:
        secs = int(duration or DEFAULT_SLIDE_SECONDS)
    if secs < 1:
        raise ConnectError("a slide lasts at least 1 second")
    return {"id": asset["id"], "mute": True if mute is None else bool(mute), "duration": secs, "transition": TRANSITION_NONE}


def change_slide(slides: list[dict], position: int, assets: dict[str, dict], *, duration: int | None = None,
                 mute: bool | None = None, move_to: int | None = None) -> list[dict]:
    """Change one slide (position counts from 1): its duration, sound or place. Returns a new list."""
    out = [dict(x) for x in slides]
    if not 1 <= position <= len(out):
        raise ConnectError(f"position {position}: the playlist has {len(out)} slides")
    s = out[position - 1]
    asset = assets.get(s["id"]) or {}
    if duration is not None:
        if is_video(asset) and clip_seconds(asset) and int(duration) != clip_seconds(asset):
            raise ConnectError(f"slide {position} is a video; it plays as long as the clip ({clip_seconds(asset)} s)")
        if int(duration) < 1:
            raise ConnectError("a slide lasts at least 1 second")
        s["duration"] = int(duration)
    if mute is not None:
        s["mute"] = bool(mute)
    if move_to is not None:
        if not 1 <= move_to <= len(out):
            raise ConnectError(f"move_to {move_to}: the playlist has {len(out)} slides")
        out.insert(move_to - 1, out.pop(position - 1))
    return out


def set_image_durations(slides: list[dict], assets: dict[str, dict], duration: int) -> list[dict]:
    """Every image slide the same duration; video slides keep their clip length."""
    if int(duration) < 1:
        raise ConnectError("a slide lasts at least 1 second")
    return [dict(x, duration=int(duration)) if not is_video(assets.get(x["id"]) or {}) else dict(x) for x in slides]


_KEEP = object()


def playlist_body(playlist: dict, slides: list[dict], name: str | None = None, bgm: Any = _KEEP) -> dict:
    """The PUT body as the Connect app sends it: name, background music as a media id (or none) and every slide.

    A playlist read from Connect holds the background music as a whole media object; the app sends back only its id.
    """
    for x in slides:
        if not isinstance(x.get("transition"), int):
            x["transition"] = TRANSITION_NONE
    music = playlist.get("bgm") if bgm is _KEEP else bgm
    if isinstance(music, dict):
        music = music.get("id")
    return {"name": name or playlist.get("name"), "bgm": music or None, "contents": slides}


def assets_of(playlist: dict) -> dict[str, dict]:
    return {(c.get("asset") or {}).get("id"): c.get("asset") or {} for c in playlist.get("contents") or []
            if (c.get("asset") or {}).get("id")}


# ---------- editing automations ----------
# Connect stores days as numbers in dayOfWeek, 0 is Sunday as in cron; see _days_of_week.
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def day_numbers(days: list[str]) -> str:
    """['mon', 'fri'] -> Connect's dayOfWeek string (cron numbering, 0 = Sunday)."""
    nums = set()
    for d in days:
        key = str(d).strip().lower()[:3]
        if key not in WEEKDAYS:
            raise ConnectError(f"day '{d}': use mon, tue, wed, thu, fri, sat, sun")
        nums.add((WEEKDAYS.index(key) + 1) % 7)
    if not nums:
        raise ConnectError("give at least one day")
    return ",".join(str(n) for n in sorted(nums))


def day_names(value: Any) -> list[str] | None:
    """Connect's dayOfWeek as ['mon', ...] (None: no day filter)."""
    days = _days_of_week(value)
    return None if days is None else [WEEKDAYS[d] for d in sorted(days)]


def content_shadow(old: dict, *, playlist_id: str | None = None, layout_id: str | None = None,
                   screen_off: bool = False) -> dict:
    """A screen's part of an automation, switched to a playlist, a layout or off. Other settings stay.

    Connect drops a shadow without 'display', so it is always there.
    """
    if screen_off:
        return {"display": False}
    if bool(playlist_id) == bool(layout_id):
        raise ConnectError("give a playlist or a layout")
    sh = {k: v for k, v in (old or {}).items() if k not in ("playlistId", "layoutId", "playlistDigest", "layoutDigest")}
    sh.update(display=True, mode="digitalSignage")
    sh.update({"subMode": "playlist", "playlistId": playlist_id} if playlist_id else {"subMode": "layout", "layoutId": layout_id})
    return sh


def change_automation(automation: dict, *, name: str | None = None, enabled: bool | None = None,
                      hour: int | None = None, minute: int | None = None, schedule: int = 0,
                      on_date: date | None = None, days: list[str] | None = None,
                      playlist_id: str | None = None, layout_id: str | None = None, screen_off: bool = False,
                      device_ids: list[str] | None = None) -> dict:
    """A copy of a Connect automation with only the given fields changed. Everything else is kept, as PUT needs."""
    a = json.loads(json.dumps(automation))
    if name is not None:
        a["name"] = name
    if enabled is not None:
        a["enabled"] = bool(enabled)
    scheds = (a.setdefault("events", {}).setdefault("schedules", []))
    timing = hour is not None or minute is not None or on_date is not None or days is not None
    if timing:
        if not scheds:
            if hour is None or (on_date is None and days is None):
                raise ConnectError("this automation runs only by hand; give a time and a date or days to plan it")
            scheds.append({"hour": 0, "minute": 0})
        if not 0 <= schedule < len(scheds):
            raise ConnectError(f"schedule {schedule}: the automation has {len(scheds)}")
        s = scheds[schedule]
        if hour is not None:
            if not 0 <= int(hour) < 24:
                raise ConnectError("hour 0-23")
            s["hour"] = int(hour)
        if minute is not None:
            if not 0 <= int(minute) < 60:
                raise ConnectError("minute 0-59")
            s["minute"] = int(minute)
        if on_date is not None and days is not None:
            raise ConnectError("give a date (once) or days (every week), not both")
        if on_date is not None:  # once, as the Connect app saves it
            for k in ("dayOfWeek",):
                s.pop(k, None)
            s.update(repeatFor=1, notBefore=f"{on_date.isoformat()} 00:00:00", notAfter=f"{on_date.isoformat()} 23:59:59")
        if days is not None:
            first, last = str(s.get("notBefore") or "")[:10], str(s.get("notAfter") or "")[:10]
            if "repeatFor" in s or (first and first == last):  # a one-off becomes weekly; a date range stays
                for k in ("repeatFor", "notBefore", "notAfter"):
                    s.pop(k, None)
            s["dayOfWeek"] = day_numbers(days)
    targets = a.setdefault("actions", {}).setdefault("devices", [])
    content = playlist_id or layout_id or screen_off
    if device_ids is not None:
        by_id = {t.get("device"): t for t in targets if isinstance(t, dict)}
        template = (targets[0].get("shadow") if targets and isinstance(targets[0], dict) else None) or {}
        if not content and not template:
            raise ConnectError("new screens need content: give a playlist, a layout or screen off")
        targets[:] = [by_id.get(i) or {"device": i, "shadow": dict(template), "relayShadow": {}, "options": {}}
                      for i in dict.fromkeys(device_ids)]
    if content:
        for t in targets:
            t["shadow"] = content_shadow(t.get("shadow") or {}, playlist_id=playlist_id, layout_id=layout_id,
                                         screen_off=screen_off)
    for t in targets:
        if "display" not in (t.get("shadow") or {}):
            raise ConnectError("a screen in this automation has no display setting; Connect would drop it")
    return a
