"""Display on/off, auto reload and locate per screen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ConnectEntity, screens

# key, shadow field, action on, action off, entity category
SWITCHES = [
    ("display", "display", "display_on", "display_off", None),
    ("auto_reload", "autoReload", "enable_auto_reload", "disable_auto_reload", EntityCategory.CONFIG),
    ("locate", "locating", "start_locating", "stop_locating", EntityCategory.CONFIG),
]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        for spec in SWITCHES:
            ent = ShadowSwitch(coord, i, *spec)
            if ent.supports(spec[2]) and ent.supports(spec[3]):
                ents.append(ent)
        for key, action, field in CEC:
            ent = EnableSwitch(coord, i, key, action, field)
            if ent.supports(action) and field in ent.shadow:
                ents.append(ent)
    async_add_entities(ents)


# CEC settings: one action each, with {"enable": true|false} (schema from Connect)
CEC = [("cec_auto_on", "cec_auto_on", "cecAutoOn"), ("cec_auto_off", "cec_auto_off", "cecAutoOff")]


class ShadowSwitch(ConnectEntity, SwitchEntity):
    def __init__(self, coordinator, device_id: str, key: str, field: str, on: str, off: str, category) -> None:
        super().__init__(coordinator, device_id, key)
        self._field, self._on, self._off = field, on, off
        self._attr_entity_category = category

    @property
    def is_on(self) -> bool:
        return bool(self.shadow.get(self._field))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.run_action(self._on)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.run_action(self._off)


class EnableSwitch(ConnectEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device_id: str, key: str, action: str, field: str) -> None:
        super().__init__(coordinator, device_id, key)
        self._action, self._field = action, field

    @property
    def is_on(self) -> bool:
        return bool(self.shadow.get(self._field))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.run_action(self._action, {"enable": True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.run_action(self._action, {"enable": False})
