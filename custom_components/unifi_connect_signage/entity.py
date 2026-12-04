"""Base entity: one Home Assistant device per Connect screen."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import ConnectError, supported_actions
from .const import DOMAIN, MANUFACTURER
from .coordinator import ConnectCoordinator


class ConnectEntity(CoordinatorEntity[ConnectCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: ConnectCoordinator, device_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{device_id}-{key}"
        self._attr_translation_key = key
        d = self.device
        typ = d.get("type") or {}
        # No MAC "connections" on purpose: they would merge this device with other integrations' devices.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=d.get("name") or device_id,
            manufacturer=MANUFACTURER,
            model=typ.get("fullName") or typ.get("name"),
            model_id=typ.get("platform"),
            sw_version=d.get("firmwareVersion"),
            configuration_url=coordinator.client.device_page(device_id),
        )

    @property
    def device(self) -> dict[str, Any]:
        return self.coordinator.data.devices.get(self._device_id, {})

    @property
    def shadow(self) -> dict[str, Any]:
        return self.device.get("shadow") or {}

    @property
    def available(self) -> bool:
        return super().available and self._device_id in self.coordinator.data.devices

    def supports(self, action: str) -> bool:
        return action in supported_actions(self.device)

    def arg_enum(self, action: str, arg: str) -> list[str]:
        """Allowed values of one argument, from the schema Connect gives on its device groups."""
        prop = ((self.coordinator.data.schemas.get(action) or {}).get("properties") or {}).get(arg) or {}
        return list(prop.get("enum") or [])

    async def run_action(self, action: str, args: dict | None = None, settle: float = 2) -> None:
        if not self.device.get("online"):
            raise HomeAssistantError(f"{self.device.get('name')} is offline; Connect cannot reach it now")
        try:
            await self.coordinator.client.device_action(self.device, action, args)
        except ConnectError as err:
            raise HomeAssistantError(str(err)) from err
        await asyncio.sleep(settle)  # give the screen a moment to report its new state
        await self.coordinator.async_request_refresh()


def screens(coordinator: ConnectCoordinator) -> list[str]:
    """Connect devices that are screens (they have a display setting)."""
    return [i for i, d in coordinator.data.devices.items() if "display" in (d.get("shadow") or {})]
