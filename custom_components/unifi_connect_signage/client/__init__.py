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
]
__version__ = "0.3.1"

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

    UNVERIFIED: we assume Connect counts like cron, 0 = Sunday. All automations we have seen use all seven days.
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
