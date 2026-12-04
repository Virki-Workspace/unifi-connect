"""Restart and reload-website buttons per screen."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ConnectEntity, screens

BUTTONS = [
    ("reboot", "reboot", ButtonDeviceClass.RESTART, EntityCategory.CONFIG),
    ("refresh_website", "refresh_website", None, None),
]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        for key, action, dev_class, category in BUTTONS:
            ent = ActionButton(coord, i, key, action, dev_class, category)
            if ent.supports(action):
                ents.append(ent)
    async_add_entities(ents)


class ActionButton(ConnectEntity, ButtonEntity):
    def __init__(self, coordinator, device_id: str, key: str, action: str, dev_class, category) -> None:
        super().__init__(coordinator, device_id, key)
        self._action = action
        self._attr_device_class = dev_class
        self._attr_entity_category = category

    async def async_press(self) -> None:
        await self.run_action(self._action)
