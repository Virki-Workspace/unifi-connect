"""Home Assistant tests with a fake console (synthetic data only)."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

import custom_components.unifi_connect_signage  # noqa: E402,F401  (load before patching)

DOMAIN = "unifi_connect_signage"
DEVICE = {
    "id": "dev-1", "name": "Lobby", "online": True, "firmwareVersion": "1.0.0", "ip": "192.0.2.20",
    "lastBootTimestamp": 1700000000, "extraInfo": {"resolution": "1920x1080"},
    "type": {"fullName": "Display Cast Pro", "platform": "UC-Cast-Pro", "supportedActions": [
        {"id": f"id-{n}", "name": n} for n in (
            "display_on", "display_off", "play", "play_layout", "volume", "reboot", "switch",
            "start_locating", "stop_locating", "refresh_website", "enable_auto_reload", "disable_auto_reload",
            "rotate", "cec_auto_on", "load_website")]},
    "featureFlags": {"mode": {"enum": ["digitalSignage", "web"]}, "volume": {"min": 0, "max": 40}},
    "shadow": {"display": True, "mode": "digitalSignage", "subMode": "playlist", "playlistId": "pl-1",
               "volume": 10, "autoReload": False, "locating": False, "playlistDigest": "a",
               "rotate": "portraitSec", "cecAutoOn": True},
}
PLAYLISTS = [{"id": "pl-1", "name": "Welcome", "contents": [{"duration": 10, "asset": {"name": "a.png", "type": {"name": "PNG"}, "state": "READY"}}, {"duration": 20, "asset": {"name": "b.mp4", "type": {"name": "MP4"}, "state": "FAILED"}}]}, {"id": "pl-2", "name": "Evening", "contents": []}]
GROUPS = [{"id": "g-1", "name": "All", "supportedActions": [
    {"id": "g-rot", "name": "rotate", "args": {"type": "object", "required": ["scale"], "properties": {
        "scale": {"type": "string", "enum": ["portraitPrim", "portraitSec", "landscapePrim", "landscapeSec"]}}}},
    {"id": "g-cec", "name": "cec_auto_on", "args": {"type": "object", "required": ["enable"],
                                                    "properties": {"enable": {"type": "boolean"}}}},
    {"id": "g-sw", "name": "switch", "args": {"type": "object", "properties": {
        "mode": {"type": "string", "enum": ["digitalSignage", "web", "youtube"]}}}},
]}]
LAYOUTS = [{"id": "lay-1", "metadata": {"page": {"layout": "Clock"}}}]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class FakeClient:
    actions: list = []

    def __init__(self, *a, **kw):
        self.host = "192.0.2.10"

    def device_page(self, i):
        return f"https://{self.host}/connect/devices/all/{i}"

    async def devices(self):
        return [DEVICE]

    async def playlists(self):
        return PLAYLISTS

    async def layouts(self):
        return LAYOUTS

    async def automations(self):
        return [{"id": "au-1", "name": "Morning"}]

    async def groups(self):
        return GROUPS

    async def info(self):
        return {"consoleName": "Test console"}

    async def device_action(self, device, action, args=None):
        FakeClient.actions.append((device["id"], action, args))

    async def thumbnail_for(self, *a):
        return None


async def test_setup_and_actions(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", FakeClient), \
         patch(f"custom_components.{DOMAIN}.entity.asyncio.sleep", return_value=None):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        states = {s.entity_id: s.state for s in hass.states.async_all()}
        assert states["binary_sensor.lobby_online"] == "on"
        assert states["switch.lobby_display"] == "on"
        assert states["select.lobby_content"] == "Welcome"
        assert states["sensor.lobby_current_content"] == "Welcome"
        assert states["number.lobby_volume"] == "10"
        attrs = hass.states.get("sensor.lobby_current_content").attributes
        assert states["sensor.lobby_screen_resolution"] == "1920x1080"
        assert "text.lobby_website" in states
        assert attrs["slide_count"] == 2 and attrs["total_seconds"] == 30
        assert attrs["slides"][1] == {"position": 2, "name": "b.mp4", "type": "MP4", "duration": 20, "state": "FAILED"}
        assert "image.lobby_content_image" in states
        assert hass.states.get("select.lobby_content").attributes["options"] == ["Evening", "Welcome", "Layout: Clock"]

        await hass.services.async_call("select", "select_option",
                                       {"entity_id": "select.lobby_content", "option": "Layout: Clock"}, blocking=True)
        await hass.services.async_call("number", "set_value", {"entity_id": "number.lobby_volume", "value": 20}, blocking=True)
        await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.lobby_display"}, blocking=True)
        assert states["select.lobby_orientation"] == "portrait_sec"
        assert hass.states.get("select.lobby_mode").attributes["options"] == ["digital_signage", "web", "youtube"]
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": "select.lobby_orientation", "option": "landscape_prim"}, blocking=True)
        await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.lobby_turn_tv_on_cec"}, blocking=True)
    assert ("dev-1", "play_layout", {"layoutId": "lay-1"}) in FakeClient.actions
    assert ("dev-1", "volume", {"value": 20}) in FakeClient.actions
    assert ("dev-1", "display_off", None) in FakeClient.actions
    assert ("dev-1", "rotate", {"scale": "landscapePrim"}) in FakeClient.actions
    assert ("dev-1", "cec_auto_on", {"enable": False}) in FakeClient.actions


async def test_new_playlist_is_picked_up_at_once(hass: HomeAssistant) -> None:
    """A screen switched elsewhere to a playlist made after the last read: the select follows without waiting."""
    import copy

    dev = copy.deepcopy(DEVICE)
    lists = {"playlists": list(PLAYLISTS)}

    class Changing(FakeClient):
        async def devices(self):
            return [dev]

        async def playlists(self):
            return lists["playlists"]

    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", Changing):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        assert hass.states.get("select.lobby_content").state == "Welcome"
        lists["playlists"] = PLAYLISTS + [{"id": "pl-3", "name": "Event day", "contents": []}]
        dev["shadow"]["playlistId"] = "pl-3"
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get("select.lobby_content").state == "Event day"
        assert hass.states.get("sensor.lobby_current_content").state == "Event day"


async def test_unnamed_playlists_are_labelled_and_hidden(hass: HomeAssistant) -> None:
    """Unnamed one-image playlists get the name of their slide and are hidden, except the one the screen plays."""
    import copy

    dev = copy.deepcopy(DEVICE)
    dev["shadow"]["playlistId"] = "pl-u1"
    unnamed = [{"id": "pl-u1", "name": "pl-u1", "type": "MEDIA", "contents": [{"asset": {"name": "Welcome.png"}}]},
               {"id": "pl-u2", "name": "pl-u2", "type": "MEDIA", "contents": [{"asset": {"name": "Other.jpg"}}]}]

    class Unnamed(FakeClient):
        async def devices(self):
            return [dev]

        async def playlists(self):
            return PLAYLISTS + unnamed

    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", Unnamed):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        st = hass.states.get("select.lobby_content")
        assert st.state == "Welcome.png (one slide)"
        assert "Other.jpg (one slide)" not in st.attributes["options"]
        assert hass.states.get("sensor.lobby_current_content").state == "Welcome.png (one slide)"
