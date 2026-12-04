"""What a screen shows, plus diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import content_of
from .coordinator import layout_name, playlist_label
from .entity import ConnectEntity, screens


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        ents += [ContentSensor(coord, i), IpSensor(coord, i), FirmwareSensor(coord, i), BootSensor(coord, i)]
    async_add_entities(ents)


class ContentSensor(ConnectEntity, SensorEntity):
    """Name of the assigned playlist or layout. This is what Connect has set, not a capture of the screen."""

    _attr_icon = "mdi:television-play"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "current_content")

    @property
    def native_value(self) -> str | None:
        kind, cid = content_of(self.device)
        data = self.coordinator.data
        if kind == "playlist":
            pl = data.playlists.get(cid)
            return playlist_label(pl) if pl else cid
        if kind == "layout":
            lay = data.layouts.get(cid)
            return layout_name(lay) if lay else cid
        mode = self.shadow.get("mode")
        if mode == "web":
            return self.shadow.get("currentHomePage") or "web"
        return mode

    @property
    def extra_state_attributes(self) -> dict:
        kind, cid = content_of(self.device)
        return {"kind": kind, "content_id": cid, "mode": self.shadow.get("mode"), "orientation": self.shadow.get("rotate"),
                "screen_fit": self.shadow.get("signageScreenFit")}


class IpSensor(ConnectEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "ip_address")

    @property
    def native_value(self) -> str | None:
        return self.device.get("ip")


class FirmwareSensor(ConnectEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "firmware")

    @property
    def native_value(self) -> str | None:
        return self.device.get("firmwareVersion")


class BootSensor(ConnectEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "last_boot")

    @property
    def native_value(self) -> datetime | None:
        ts = self.device.get("lastBootTimestamp")
        if not ts:
            return None
        ts = ts / 1000 if ts > 10**11 else ts  # Connect may give seconds or milliseconds
        return datetime.fromtimestamp(ts, tz=timezone.utc)
