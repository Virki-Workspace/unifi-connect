"""Editing actions in Home Assistant (synthetic data only)."""

import copy

import pytest

from tests.test_offline_editing import AUTO, IMG, IMG2, PL, VID

# ---------- Home Assistant actions ----------
ha = pytest.importorskip("pytest_homeassistant_custom_component")

from unittest.mock import patch  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from tests.test_ha import DOMAIN, FakeClient  # noqa: E402

LIVE_PL = [copy.deepcopy(PL), {"id": "pl-2", "name": "Evening", "type": "PLAYLIST", "contents": [
    {"id": "s9", "duration": 5, "mute": True, "transition": -1, "asset": IMG}]}]
LIVE_AUTO = [copy.deepcopy(AUTO)]


class Editing(FakeClient):
    saved: list = []

    async def playlists(self):
        return copy.deepcopy(LIVE_PL)

    async def playlist(self, pid):
        return next(p for p in copy.deepcopy(LIVE_PL) if p["id"] == pid)

    async def automations(self):
        return copy.deepcopy(LIVE_AUTO)

    async def automation(self, aid):
        return copy.deepcopy(LIVE_AUTO[0])

    async def media(self):
        return [IMG, VID, IMG2, {"id": "m-mp3", "name": "tune.mp3", "mime": "audio/mpeg", "state": "READY"}]

    async def folders(self):
        return [{"id": "root", "type": "ROOT", "name": "/"}, {"id": "f-1", "name": "Posters", "parent": "root"}]

    async def save_playlist(self, pl, slides, name=None, *, bgm=None, change_bgm=False):
        Editing.saved.append(("playlist", pl["id"], copy.deepcopy(slides), name) + ((("bgm", bgm),) if change_bgm else ()))

    async def update_automation(self, a, force=False):
        Editing.saved.append(("automation", a))

    async def delete_playlist(self, pid):
        Editing.saved.append(("delete", pid))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


async def test_edit_actions(hass: HomeAssistant) -> None:
    Editing.saved = []
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", Editing):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        call = lambda s, d: hass.services.async_call(DOMAIN, s, d, blocking=True, return_response=True)  # noqa: E731

        r = await call("edit_slide", {"playlist": "welcome", "position": 1, "duration": 12, "move_to": 3})
        assert r == {"playlist": "Welcome", "slides": 3, "seconds": 29}
        assert [(x["id"], x["duration"]) for x in Editing.saved[-1][2]] == [("m-vid", 9), ("m-img2", 8), ("m-img", 12)]

        await call("add_slide", {"playlist": "Welcome", "media": "c.jpg", "position": 1, "duration": 7})
        assert Editing.saved[-1][2][0] == {"id": "m-img2", "mute": True, "duration": 7, "transition": -1}

        await call("remove_slide", {"playlist": "Welcome", "position": 2})
        assert [x["id"] for x in Editing.saved[-1][2]] == ["m-img", "m-img2"]

        await call("set_slides", {"playlist": "pl-1", "slides": [{"media": "m-vid", "mute": False}, {"media": "a.png", "duration": 4}]})
        assert Editing.saved[-1][2] == [{"id": "m-vid", "mute": False, "duration": 9, "transition": -1},
                                        {"id": "m-img", "mute": True, "duration": 4, "transition": -1}]

        await call("edit_playlist", {"playlist": "Welcome", "image_duration": 20})
        assert [x["duration"] for x in Editing.saved[-1][2]] == [20, 9, 20]

        await call("edit_playlist", {"playlist": "Welcome", "background_music": "tune.mp3"})
        assert Editing.saved[-1][-1] == ("bgm", "m-mp3")
        await call("edit_playlist", {"playlist": "Welcome", "background_music": "none"})
        assert Editing.saved[-1][-1] == ("bgm", None)
        with pytest.raises(HomeAssistantError, match="not a sound file"):
            await call("edit_playlist", {"playlist": "Welcome", "background_music": "a.png"})

        with pytest.raises(HomeAssistantError, match="video"):
            await call("edit_slide", {"playlist": "Welcome", "position": 2, "duration": 30})
        # the screen shows Welcome (pl-1) and the automation switches to it: deleting is refused
        with pytest.raises(HomeAssistantError, match="in use"):
            await call("delete_playlist", {"playlist": "Welcome"})
        from custom_components.unifi_connect_signage.editing import layouts_using
        coord = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
        coord.data.layouts["lay-9"] = {"id": "lay-9", "metadata": {"page": {"layout": "Hall", "elements": [{"playlistId": "pl-2"}]}}}
        assert layouts_using(coord, "pl-2") == ["layout Hall"]
        with pytest.raises(HomeAssistantError, match="layout Hall"):
            await call("delete_playlist", {"playlist": "Evening"})
        del coord.data.layouts["lay-9"]
        await call("delete_playlist", {"playlist": "Evening"})
        assert Editing.saved[-1] == ("delete", "pl-2")

        r = await call("edit_automation", {"automation": "morning", "time": "08:15:00", "days": ["mon", "tue"],
                                           "content": "Evening", "enabled": False})
        new = Editing.saved[-1][1]
        assert new["enabled"] is False and new["icon"] == "14c55034"
        assert new["events"]["schedules"][0] == {"hour": 8, "minute": 15, "dayOfWeek": "1,2"}
        assert new["actions"]["devices"][0]["shadow"]["playlistId"] == "pl-2"
        assert r["summary"]["schedules"] == [{"time": "08:15", "days": ["mon", "tue"]}]

        lib = await call("get_library", {})
        c = lib["consoles"][0]
        assert [p["name"] for p in c["playlists"]] == ["Evening", "Welcome"]
        welcome = next(p for p in c["playlists"] if p["name"] == "Welcome")
        assert welcome["slides"][1]["video"] is True and welcome["slides"][1]["clip_seconds"] == 9
        assert any("screen Lobby" == u for u in welcome["used_by"])
        assert {m["name"] for m in c["media"]} == {"a.png", "b.mp4", "c.jpg", "tune.mp3"}
        assert c["folders"] == ["/", "Posters"]
        assert c["automations"][0]["name"] == "Morning"


async def test_upload_needs_allowed_path(hass: HomeAssistant, tmp_path) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", Editing):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        with pytest.raises(HomeAssistantError, match="may not read"):
            await hass.services.async_call(DOMAIN, "upload_media", {"file": "/etc/passwd.png"}, blocking=True,
                                           return_response=True)


async def test_new_name_found_without_waiting(hass: HomeAssistant) -> None:
    """A playlist made or renamed a moment ago is found at once (the lookup reads the console again)."""
    Editing.saved = []
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.0.2.10", "username": "u", "password": "p"})
    entry.add_to_hass(hass)
    with patch(f"custom_components.{DOMAIN}.ConnectClient", Editing):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
        LIVE_PL.append({"id": "pl-3", "name": "Brand new", "type": "PLAYLIST", "contents": [
            {"id": "s7", "duration": 5, "mute": True, "transition": -1, "asset": IMG}]})
        try:
            r = await hass.services.async_call(DOMAIN, "edit_slide", {"playlist": "Brand new", "position": 1, "duration": 6},
                                               blocking=True, return_response=True)
            assert r["playlist"] == "Brand new" and Editing.saved[-1][1] == "pl-3"
        finally:
            LIVE_PL.pop()
