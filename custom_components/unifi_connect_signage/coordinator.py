"""Polling of UniFi Connect: screens every scan interval, playlists and layouts less often."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from datetime import tzinfo

from homeassistant.util import dt as dt_util

from .client import ConnectAuthError, ConnectClient, ConnectError, action_schemas, content_of
from .const import CONTENT_REFRESH, DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass
class ConnectData:
    devices: dict[str, dict] = field(default_factory=dict)
    playlists: dict[str, dict] = field(default_factory=dict)
    layouts: dict[str, dict] = field(default_factory=dict)
    automations: dict[str, dict] = field(default_factory=dict)
    groups: list[dict] = field(default_factory=list)
    schemas: dict[str, dict] = field(default_factory=dict)  # action name -> JSON schema of its arguments
    info: dict[str, Any] = field(default_factory=dict)


def is_named(playlist: dict) -> bool:
    """Connect gives the playlists it makes by itself (type MEDIA) their own id as name."""
    name = playlist.get("name")
    return bool(name) and name != playlist.get("id")


def playlist_label(playlist: dict) -> str:
    """A readable name, also for the unnamed playlists Connect makes when someone puts one image on a screen."""
    if is_named(playlist):
        return playlist["name"]
    contents = playlist.get("contents") or []
    first = ((contents[0] if contents else {}).get("asset") or {}).get("name")
    if first:
        return f"{first} (one slide)" if len(contents) == 1 else f"{first} + {len(contents) - 1} more (unnamed)"
    return f"Unnamed playlist {str(playlist.get('id', ''))[:8]}"


def layout_name(layout: dict) -> str:
    page = ((layout.get("metadata") or layout).get("page")) or {}
    return page.get("layout") or layout.get("name") or layout.get("id", "")


def describe_shadow(data: "ConnectData", shadow: dict) -> str:
    """What an automation sets a screen to, in words: 'Welcome', 'Layout: Clock', 'Website https://...', 'Screen off'."""
    if shadow.get("display") is False:
        return "Screen off"
    if shadow.get("layoutId") and shadow.get("subMode") == "layout":
        lay = data.layouts.get(shadow["layoutId"])
        return "Layout: " + (layout_name(lay) if lay else shadow["layoutId"])
    if shadow.get("playlistId") and shadow.get("mode", "digitalSignage") == "digitalSignage":
        pl = data.playlists.get(shadow["playlistId"])
        return playlist_label(pl) if pl else shadow["playlistId"]
    if shadow.get("mode") == "web":
        return f"Website {shadow.get('currentHomePage') or ''}".strip()
    if shadow.get("mode") == "youtube":
        return f"YouTube {shadow.get('currentYouTubePage') or ''}".strip()
    return "Screen on" if shadow.get("display") else "Settings"


class ConnectCoordinator(DataUpdateCoordinator[ConnectData]):
    """One coordinator per console."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: ConnectClient, interval: int) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=timedelta(seconds=interval))
        self.client = client
        self._content_at = None
        self.media_index: dict[str, dict] = {}  # media items seen in the library, so their pictures open too
        self._looked_up: set[str] = set()  # content ids we already re-read once for; a deleted playlist must not cause a full read every round

    async def _async_update_data(self) -> ConnectData:
        old = self.data or ConnectData()
        try:
            devices = {d["id"]: d for d in await self.client.devices() if d.get("id")}
            now = dt_util.utcnow()
            if self._content_at is None or now - self._content_at > CONTENT_REFRESH or self._unknown_content(devices, old):
                playlists = {p["id"]: p for p in await self.client.playlists() if p.get("id")}
                layouts = {x["id"]: x for x in await self.client.layouts() if x.get("id")}
                automations = {a["id"]: a for a in await self.client.automations() if a.get("id")}
                info = await self.client.info()
                groups = await self.client.groups()
                self._content_at = now
            else:
                playlists, layouts, automations, info, groups = old.playlists, old.layouts, old.automations, old.info, old.groups
        except ConnectAuthError as err:
            raise ConfigEntryAuthFailed("the console refused the Connect account") from err
        except ConnectError as err:
            raise UpdateFailed(str(err)) from err
        return ConnectData(devices=devices, playlists=playlists, layouts=layouts, automations=automations, info=info,
                           groups=groups, schemas=action_schemas(groups))

    def _unknown_content(self, devices: dict[str, dict], old: ConnectData) -> bool:
        """A screen shows a playlist or layout we have not read yet (made or renamed elsewhere): read them now.

        This keeps the Content select in step with Connect, so its state never points at a stale list.
        """
        for d in devices.values():
            kind, cid = content_of(d)
            missing = (kind == "playlist" and cid not in old.playlists) or (kind == "layout" and cid not in old.layouts)
            if missing and cid not in self._looked_up:
                self._looked_up.add(cid)
                return True
        return False

    @property
    def console_tz(self) -> tzinfo:
        """Connect runs schedules in the console's time zone (configs/info), not Home Assistant's."""
        name = (self.data.info if self.data else {}).get("timezone")
        return (dt_util.get_time_zone(name) if name else None) or dt_util.get_default_time_zone()

    def remember_media(self, items) -> None:
        for m in items:
            if isinstance(m, dict) and m.get("id"):
                self.media_index[m["id"]] = m

    def refresh_content_soon(self) -> None:
        """Make the next update also re-read playlists and layouts."""
        self._content_at = None
