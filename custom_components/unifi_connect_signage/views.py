"""Open the slides of a playlist (images and video clips) from Home Assistant.

The console needs a login for every file, so a browser cannot open Connect's own links. Home Assistant passes the
file through instead, at /api/unifi_connect_signage/<entry>/<asset>/<thumb|file>. The links in the slide list are
signed (valid for a day), so they open from a dashboard, a markdown card or a phone without extra steps.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .client import ConnectError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

URL = f"/api/{DOMAIN}/{{entry_id}}/{{asset_id}}/{{kind}}"
SIGN_FOR = timedelta(days=1)
RESIGN_AFTER = 12 * 3600  # seconds: make a fresh link well before the old one runs out
PASS_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag")


def find_asset(data, asset_id: str, media_index: dict | None = None) -> dict | None:
    if media_index and asset_id in media_index:
        return media_index[asset_id]
    for pl in data.playlists.values():
        for item in pl.get("contents") or []:
            asset = item.get("asset") or {}
            if asset.get("id") == asset_id:
                return asset
    return None


def plain_thumbnail(asset: dict) -> str | None:
    """The thumbnail in the asset's own shape (no pixelSize); else any."""
    thumbs = [t for t in asset.get("thumbnails") or [] if t.get("path")]
    plain = [t for t in thumbs if not t.get("pixelSize")]
    return ((plain or thumbs or [{}])[0]).get("path")


class AssetView(HomeAssistantView):
    url = URL
    name = f"api:{DOMAIN}:asset"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, entry_id: str, asset_id: str, kind: str) -> web.StreamResponse:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if not entry or entry.domain != DOMAIN or not hasattr(entry, "runtime_data") or kind not in ("thumb", "file"):
            raise web.HTTPNotFound
        coord = entry.runtime_data
        asset = find_asset(coord.data, asset_id, getattr(coord, "media_index", None))
        path = (plain_thumbnail(asset) if kind == "thumb" else asset.get("path")) if asset else None
        if not path:
            raise web.HTTPNotFound
        fwd = {"Range": request.headers["Range"]} if "Range" in request.headers else None
        try:
            async with coord.client.open_file(path, fwd) as resp:
                out = web.StreamResponse(status=resp.status,
                                         headers={h: resp.headers[h] for h in PASS_HEADERS if h in resp.headers})
                out.headers["Cache-Control"] = "private, max-age=3600"
                await out.prepare(request)
                async for chunk in resp.content.iter_chunked(256 * 1024):
                    await out.write(chunk)
                await out.write_eof()
                return out
        except ConnectError as err:
            _LOGGER.debug("asset %s: %s", asset_id, err)
            raise web.HTTPBadGateway from err


class Signer:
    """Signed links per asset, made again after RESIGN_AFTER so state attributes do not change every poll."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass, self.entry_id = hass, entry_id
        self._cache: dict[str, tuple[float, str]] = {}

    def link(self, asset_id: str, kind: str) -> str | None:
        key = f"{asset_id}/{kind}"
        hit = self._cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < RESIGN_AFTER:
            return hit[1]
        try:
            from homeassistant.components.http.auth import async_sign_path
            url = async_sign_path(self.hass, URL.format(entry_id=self.entry_id, asset_id=asset_id, kind=kind),
                                  SIGN_FOR, use_content_user=True)
        except Exception:  # noqa: BLE001  no http component (tests) or no signing secret yet
            return None
        self._cache[key] = (now, url)
        return url
