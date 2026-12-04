"""A picture of the content assigned to each screen, for a tile overview on a dashboard.

This is the first slide of the assigned playlist (or the layout thumbnail), not a capture of
the screen: the Connect API has no screenshot. It is fetched again only when the content changes.
"""

from __future__ import annotations

import logging

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from html import escape

from .client import ConnectError, content_of, screen_is_portrait
from .entity import ConnectEntity, screens

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    async_add_entities(ContentImage(hass, coord, i) for i in screens(coord))


class ContentImage(ConnectEntity, ImageEntity):
    def __init__(self, hass: HomeAssistant, coordinator, device_id: str) -> None:
        ConnectEntity.__init__(self, coordinator, device_id, "content_image")
        ImageEntity.__init__(self, hass)
        self._key = self._digest()
        self._attr_image_last_updated = dt_util.utcnow()
        self._cache: tuple[object, bytes | None] | None = None

    def _digest(self) -> tuple:
        sh = self.shadow
        return (content_of(self.device), sh.get("playlistDigest"), sh.get("layoutDigest"), sh.get("rotate"),
                sh.get("signageScreenFit"), sh.get("mode"), sh.get("currentHomePage"), sh.get("currentYouTubePage"))

    @callback
    def _handle_coordinator_update(self) -> None:
        key = self._digest()
        if key != self._key:
            self._key = key
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        if self._cache and self._cache[0] == self._key:
            return self._cache[1]
        sh = self.shadow
        if sh.get("mode") in ("web", "youtube"):
            # No screenshot exists for a website; show a card with the address instead.
            self._attr_content_type = "image/svg+xml"
            self._cache = (self._key, web_card(sh, screen_is_portrait(self.device)))
            return self._cache[1]
        data = self.coordinator.data
        try:
            got = await self.coordinator.client.thumbnail_for(
                self.device, list(data.playlists.values()), list(data.layouts.values()))
        except ConnectError as err:
            _LOGGER.debug("no content image for %s: %s", self._device_id, err)
            got = None
        if got:
            self._attr_content_type = got[1].split(";")[0] or "image/jpeg"
        self._cache = (self._key, got[0] if got else None)
        return self._cache[1]


def web_card(shadow: dict, portrait: bool) -> bytes:
    """A plain picture saying which website (or YouTube page) the screen shows, in the screen's shape."""
    youtube = shadow.get("mode") == "youtube"
    url = (shadow.get("currentYouTubePage") if youtube else shadow.get("currentHomePage")) or "(no address set)"
    w, h = (540, 960) if portrait else (960, 540)
    per = 26 if portrait else 46
    lines = [url[i:i + per] for i in range(0, min(len(url), per * 6), per)]
    text = "".join(f'<tspan x="{w // 2}" dy="{"0" if n == 0 else "1.3em"}">{escape(t)}</tspan>' for n, t in enumerate(lines))
    title = "YouTube" if youtube else "Website"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="100%" height="100%" fill="#1f2933"/>'
            f'<text x="{w // 2}" y="{h // 2 - 60}" fill="#e4e7eb" font-family="sans-serif" font-size="44" '
            f'text-anchor="middle">{title}</text>'
            f'<text x="{w // 2}" y="{h // 2}" fill="#9aa5b1" font-family="monospace" font-size="22" '
            f'text-anchor="middle">{text}</text></svg>').encode()
