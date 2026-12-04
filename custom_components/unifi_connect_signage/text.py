"""Web address shown in web mode."""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ConnectEntity, screens


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = [WebsiteText(coord, i) for i in screens(coord)]
    async_add_entities(e for e in ents if e.supports("load_website"))


class WebsiteText(ConnectEntity, TextEntity):
    """Setting a value loads that page on the screen (and switches it to web mode)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = TextMode.TEXT
    _attr_native_max = 1024
    _attr_icon = "mdi:web"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "website")

    @property
    def native_value(self) -> str | None:
        return self.shadow.get("currentHomePage") or ""

    async def async_set_value(self, value: str) -> None:
        if not value.startswith(("https://", "http://")):
            raise HomeAssistantError("give a full address starting with https://")
        await self.run_action("load_website", {"url": value})
