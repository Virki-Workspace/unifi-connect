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

from .client import ConnectError, content_of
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
                sh.get("signageScreenFit"))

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
