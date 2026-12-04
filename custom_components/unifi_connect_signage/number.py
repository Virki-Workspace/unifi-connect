"""Volume (and brightness, where the screen offers it) per screen."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ConnectEntity, screens

# key, shadow field, action, fallback max (a Display Cast Pro reports volume 0-40)
NUMBERS = [
    ("volume", "volume", "volume", 40),
    ("brightness", "brightness", "brightness", 255),
]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        for spec in NUMBERS:
            ent = ShadowNumber(coord, i, *spec)
            if ent.supports(spec[2]) and spec[1] in ent.shadow:
                ents.append(ent)
    async_add_entities(ents)


class ShadowNumber(ConnectEntity, NumberEntity):
    _attr_mode = NumberMode.SLIDER
    _attr_native_step = 1

    def __init__(self, coordinator, device_id: str, key: str, field: str, action: str, fallback_max: int) -> None:
        super().__init__(coordinator, device_id, key)
        self._field, self._action = field, action
        flags = (self.device.get("featureFlags") or {}).get(field) or {}
        extra = self.device.get("extraInfo") or {}
        self._attr_native_min_value = flags.get("min", 0)
        self._attr_native_max_value = flags.get("max") or extra.get(f"max{field.capitalize()}") or fallback_max

    @property
    def native_value(self) -> float | None:
        return self.shadow.get(self._field)

    async def async_set_native_value(self, value: float) -> None:
        await self.run_action(self._action, {"value": int(value)})
