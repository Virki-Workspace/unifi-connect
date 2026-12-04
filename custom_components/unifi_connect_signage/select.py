"""Choose what a screen shows (playlist or layout) and its mode."""

from __future__ import annotations

import re

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import content_of
from .const import CONF_HIDE_UNNAMED
from .coordinator import is_named, layout_name, playlist_label
from .entity import ConnectEntity, screens

LAYOUT_PREFIX = "Layout: "


def option_key(value: str) -> str:
    """Connect values such as 'portraitPrim' become option keys 'portrait_prim' (Home Assistant translations need lower case)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()


class KeyedSelect:
    """Shows Connect's values as lower-case option keys, and sends the original value back."""

    def _raw_values(self) -> list[str]:
        raise NotImplementedError

    @property
    def _keys(self) -> dict[str, str]:
        return {option_key(v): v for v in self._raw_values()}

    @property
    def options(self) -> list[str]:
        return list(self._keys)

    def _key_of(self, raw: str | None) -> str | None:
        return option_key(raw) if raw and raw in self._raw_values() else None

    def _raw_of(self, key: str) -> str:
        if key not in self._keys:
            raise HomeAssistantError(f"not allowed: {key}")
        return self._keys[key]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents = []
    for i in screens(coord):
        content = ContentSelect(coord, i)
        if content.supports("play") or content.supports("play_layout"):
            ents.append(content)
        mode = ModeSelect(coord, i)
        if mode.supports("switch") and mode.options:
            ents.append(mode)
        for spec in SETTINGS:
            ent = SettingSelect(coord, i, *spec)
            if ent.supports(spec[1]) and ent.options:
                ents.append(ent)
    async_add_entities(ents)


# key, action, argument, shadow field. The allowed values come from Connect (the action's argument schema).
SETTINGS = [
    ("orientation", "rotate", "scale", "rotate"),
    ("screen_fit", "signage_screen_fit", "value", "signageScreenFit"),
    ("hdmi_resolution", "set_hdmi_resolution", "resolution", "hdmiRes"),
]


class ContentSelect(ConnectEntity, SelectEntity):
    """All playlists, then all layouts (prefixed). Names are made unique with a short id where needed."""

    _attr_icon = "mdi:playlist-play"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "content")

    def _choices(self) -> dict[str, tuple[str, str]]:
        out: dict[str, tuple[str, str]] = {}
        data = self.coordinator.data
        hide_unnamed = self.coordinator.config_entry.options.get(CONF_HIDE_UNNAMED, True)
        current = content_of(self.device)
        if self.supports("play"):
            for pid, p in sorted(data.playlists.items(), key=lambda kv: playlist_label(kv[1]).lower()):
                if hide_unnamed and not is_named(p) and current != ("playlist", pid):
                    continue  # unnamed one-image playlists; the one this screen plays stays visible
                label = playlist_label(p)
                out[label if label not in out else f"{label} ({pid[:6]})"] = ("playlist", pid)
        if self.supports("play_layout"):
            for lid, lay in sorted(data.layouts.items(), key=lambda kv: layout_name(kv[1]).lower()):
                label = LAYOUT_PREFIX + layout_name(lay)
                out[label if label not in out else f"{label} ({lid[:6]})"] = ("layout", lid)
        return out

    @property
    def options(self) -> list[str]:
        return list(self._choices())

    @property
    def current_option(self) -> str | None:
        want = content_of(self.device)
        return next((label for label, v in self._choices().items() if v == want), None)

    async def async_select_option(self, option: str) -> None:
        choice = self._choices().get(option)
        if not choice:
            raise HomeAssistantError(f"unknown content: {option}")
        kind, cid = choice
        if kind == "layout":
            await self.run_action("play_layout", {"layoutId": cid})
        else:
            await self.run_action("play", {"playlistId": cid})


class ModeSelect(KeyedSelect, ConnectEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "mode")

    def _raw_values(self) -> list[str]:
        # The switch action's own schema first: featureFlags also lists modes that switch does not accept.
        return self.arg_enum("switch", "mode") or list(((self.device.get("featureFlags") or {}).get("mode") or {}).get("enum") or [])

    @property
    def current_option(self) -> str | None:
        return self._key_of(self.shadow.get("mode"))

    async def async_select_option(self, option: str) -> None:
        await self.run_action("switch", {"mode": self._raw_of(option)})


class SettingSelect(KeyedSelect, ConnectEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device_id: str, key: str, action: str, arg: str, field: str) -> None:
        super().__init__(coordinator, device_id, key)
        self._action, self._arg, self._field = action, arg, field

    def _raw_values(self) -> list[str]:
        return self.arg_enum(self._action, self._arg)

    @property
    def current_option(self) -> str | None:
        return self._key_of(self.shadow.get(self._field))

    async def async_select_option(self, option: str) -> None:
        await self.run_action(self._action, {self._arg: self._raw_of(option)})
