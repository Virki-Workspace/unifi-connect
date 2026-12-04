"""Online state of each screen."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ConnectEntity, screens


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    async_add_entities(OnlineSensor(coord, i) for i in screens(coord))


class OnlineSensor(ConnectEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "online")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and self._device_id in self.coordinator.data.devices

    @property
    def is_on(self) -> bool:
        return bool(self.device.get("online"))
