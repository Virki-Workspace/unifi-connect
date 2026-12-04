"""What a screen shows, plus diagnostics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import automation_runs, content_of
from .coordinator import describe_shadow, layout_name, playlist_label
from .entity import ConnectEntity, screens


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        ents += [ContentSensor(coord, i), IpSensor(coord, i), FirmwareSensor(coord, i), BootSensor(coord, i),
                 ResolutionSensor(coord, i), GroupsSensor(coord, i), NextSwitchSensor(coord, i)]
    async_add_entities(ents)


class ContentSensor(ConnectEntity, SensorEntity):
    """Name of the assigned playlist or layout. This is what Connect has set, not a capture of the screen."""

    _attr_icon = "mdi:television-play"
    _unrecorded_attributes = frozenset({"slides"})  # can be long; keep it out of the history database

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
        attrs = {"kind": kind, "content_id": cid, "mode": self.shadow.get("mode"), "orientation": self.shadow.get("rotate"),
                 "screen_fit": self.shadow.get("signageScreenFit")}
        if kind == "playlist":
            pl = self.coordinator.data.playlists.get(cid) or {}
            slides = []
            for n, item in enumerate(pl.get("contents") or [], start=1):
                asset = item.get("asset") or {}
                slide = {"position": n, "name": asset.get("name") or asset.get("id"),
                         "type": (asset.get("type") or {}).get("name") or asset.get("mime"),
                         "duration": item.get("duration"), "state": asset.get("state")}
                signer = getattr(self.coordinator, "signer", None)
                if signer and asset.get("id"):
                    # links that open the image or clip through Home Assistant (signed, valid for a day)
                    slide["thumb"] = signer.link(asset["id"], "thumb")
                    slide["url"] = signer.link(asset["id"], "file")
                slides.append(slide)
            attrs.update(slides=slides, slide_count=len(slides),
                         total_seconds=sum(int(x["duration"] or 0) for x in slides))
        return attrs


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


class ResolutionSensor(ConnectEntity, SensorEntity):
    """Output resolution the player reports for the connected screen (from HDMI). Connect gives no screen make or model."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:monitor-screenshot"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "screen_resolution")

    @property
    def native_value(self) -> str | None:
        return (self.device.get("extraInfo") or {}).get("resolution") or None

    @property
    def extra_state_attributes(self) -> dict:
        return {"hdmi_setting": self.shadow.get("hdmiRes"), "tv_supports_cec": self.shadow.get("isSupportCec")}


class GroupsSensor(ConnectEntity, SensorEntity):
    """The Connect groups this screen is in, e.g. 'Hall 1'. Change them with the add/remove group actions."""

    _attr_icon = "mdi:folder-multiple-outline"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "groups")

    def _groups(self) -> list[dict]:
        return [g if isinstance(g, dict) else {"id": g} for g in self.device.get("groups") or []]

    @property
    def native_value(self) -> str:
        names = sorted(g.get("name") or g.get("id") or "" for g in self._groups())
        return ", ".join(names)[:255] if names else "none"

    @property
    def extra_state_attributes(self) -> dict:
        return {"groups": [{"id": g.get("id"), "name": g.get("name")} for g in self._groups()]}


class NextSwitchSensor(ConnectEntity, SensorEntity):
    """When a Connect automation next switches this screen, and to what (looks 14 days ahead)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "next_switch")

    def _next(self) -> dict | None:
        now = datetime.now(timezone.utc)
        runs = automation_runs(self.coordinator.data.automations, now, now + timedelta(days=14),
                               self.coordinator.console_tz, device_id=self._device_id)
        return runs[0] if runs else None

    @property
    def native_value(self) -> datetime | None:
        nxt = self._next()
        return nxt["at"] if nxt else None

    @property
    def extra_state_attributes(self) -> dict:
        nxt = self._next()
        if not nxt:
            return {}
        shadow = nxt["devices"][0]["shadow"] if nxt["devices"] else {}
        return {"automation": nxt["name"], "automation_id": nxt["automation"],
                "switches_to": describe_shadow(self.coordinator.data, shadow)}
