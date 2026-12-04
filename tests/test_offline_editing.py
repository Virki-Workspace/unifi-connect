"""Editing playlists and automations without Home Assistant (synthetic data only)."""

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

# Load the client on its own, so these tests run without Home Assistant installed.
if "unifi_connect_client" not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        "unifi_connect_client",
        Path(__file__).resolve().parents[1] / "custom_components/unifi_connect_signage/client/__init__.py")
    sys.modules["unifi_connect_client"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["unifi_connect_client"])
_client = sys.modules["unifi_connect_client"]
ConnectError, change_automation, change_slide = _client.ConnectError, _client.change_automation, _client.change_slide
day_names, day_numbers, new_slide = _client.day_names, _client.day_numbers, _client.new_slide
playlist_body, set_image_durations, slides_of = _client.playlist_body, _client.set_image_durations, _client.slides_of

IMG = {"id": "m-img", "name": "a.png", "mime": "image/png", "type": {"name": "PNG"}, "state": "READY"}
VID = {"id": "m-vid", "name": "b.mp4", "mime": "video/mp4", "type": {"name": "MP4"}, "state": "READY",
       "metadata": {"duration": 9}}
IMG2 = {"id": "m-img2", "name": "c.jpg", "mime": "image/jpeg", "type": {"name": "JPEG"}, "state": "READY"}
PL = {"id": "pl-1", "name": "Welcome", "bgm": {"id": "music-1", "name": "tune.mp3"}, "type": "PLAYLIST", "folder": "f-1", "contents": [
    {"id": "slide-1", "duration": 5, "mute": True, "transition": -1, "asset": IMG},
    {"id": "slide-2", "duration": 9, "mute": False, "transition": -1, "asset": VID},
    {"id": "slide-3", "duration": 8, "mute": True, "transition": -1, "asset": IMG2}]}
ASSETS = {a["id"]: a for a in (IMG, VID, IMG2)}


def test_slides_use_media_ids_and_keep_settings():
    s = slides_of(PL)
    assert [x["id"] for x in s] == ["m-img", "m-vid", "m-img2"]  # the media id, not the slide's own id
    assert s[1] == {"id": "m-vid", "mute": False, "duration": 9, "transition": -1}


def test_change_slide_duration_move_and_video_guard():
    s = change_slide(slides_of(PL), 1, ASSETS, duration=12)
    assert s[0]["duration"] == 12 and slides_of(PL)[0]["duration"] == 5  # a new list
    s = change_slide(slides_of(PL), 3, ASSETS, move_to=1)
    assert [x["id"] for x in s] == ["m-img2", "m-img", "m-vid"]
    with pytest.raises(ConnectError, match="video"):
        change_slide(slides_of(PL), 2, ASSETS, duration=20)
    with pytest.raises(ConnectError, match="3 slides"):
        change_slide(slides_of(PL), 4, ASSETS, duration=20)
    assert change_slide(slides_of(PL), 2, ASSETS, mute=True)[1]["mute"] is True


def test_image_durations_leave_video_and_body_keeps_music():
    s = set_image_durations(slides_of(PL), ASSETS, 15)
    assert [x["duration"] for x in s] == [15, 9, 15]
    body = playlist_body(PL, s)
    assert body["bgm"] == "music-1" and body["name"] == "Welcome"
    s[0]["transition"] = "none"
    assert playlist_body(PL, s)["contents"][0]["transition"] == -1  # Connect refuses a string


def test_new_slide():
    assert new_slide(IMG) == {"id": "m-img", "mute": True, "duration": 5, "transition": -1}
    assert new_slide(VID, duration=30)["duration"] == 9  # a video plays as long as the clip
    with pytest.raises(ConnectError, match="failed"):
        new_slide({**IMG, "state": "FAILED"})


AUTO = {"id": "au-1", "name": "Morning", "icon": "14c55034", "enabled": True, "createdAt": 1, "updatedAt": 2,
        "events": {"schedules": [{"hour": 7, "minute": 30, "dayOfWeek": "0,1,2,3,4,5,6"}]},
        "actions": {"devices": [{"device": "d1", "shadow": {"display": True, "mode": "digitalSignage", "subMode": "playlist",
                                                            "playlistId": "pl-1", "rotate": "portraitSec", "volume": 30},
                                 "relayShadow": {}, "options": {}}],
                    "zones": [], "keypads": []}}


def test_change_automation_keeps_everything_else():
    new = change_automation(AUTO, hour=8, minute=0, layout_id="lay-1")
    assert AUTO["events"]["schedules"][0]["hour"] == 7  # the original is untouched
    assert new["events"]["schedules"][0] == {"hour": 8, "minute": 0, "dayOfWeek": "0,1,2,3,4,5,6"}
    sh = new["actions"]["devices"][0]["shadow"]
    assert sh == {"display": True, "mode": "digitalSignage", "subMode": "layout", "layoutId": "lay-1",
                  "rotate": "portraitSec", "volume": 30}
    assert new["icon"] == "14c55034" and new["actions"]["zones"] == [] and new["actions"]["devices"][0]["relayShadow"] == {}
    off = change_automation(AUTO, screen_off=True)
    assert off["actions"]["devices"][0]["shadow"] == {"display": False}


def test_change_automation_dates_days_and_screens():
    once = change_automation(AUTO, on_date=date(2026, 12, 10))
    s = once["events"]["schedules"][0]
    assert "dayOfWeek" not in s and s["notBefore"] == "2026-12-10 00:00:00" and s["repeatFor"] == 1
    weekly = change_automation(once, days=["mon", "fri"])
    s = weekly["events"]["schedules"][0]
    assert s["dayOfWeek"] == "1,5" and "notBefore" not in s
    assert day_names("1,5") == ["mon", "fri"] and day_numbers(["sun"]) == "0"
    more = change_automation(AUTO, device_ids=["d1", "d2"])
    assert [t["device"] for t in more["actions"]["devices"]] == ["d1", "d2"]
    assert more["actions"]["devices"][1]["shadow"]["playlistId"] == "pl-1"
    manual = {**AUTO, "events": {"schedules": []}}
    with pytest.raises(ConnectError, match="by hand"):
        change_automation(manual, hour=9)
    planned = change_automation(manual, hour=9, minute=15, days=["sat"])
    assert planned["events"]["schedules"] == [{"hour": 9, "minute": 15, "dayOfWeek": "6"}]


def test_days_keep_a_date_range():
    ranged = {**AUTO, "events": {"schedules": [{"hour": 8, "minute": 0, "dayOfWeek": "0,1,2,3,4,5,6",
                                                "notBefore": "2026-12-10 00:00:00", "notAfter": "2026-12-12 23:59:59"}]}}
    s = change_automation(ranged, days=["mon"])["events"]["schedules"][0]
    assert s["notBefore"] == "2026-12-10 00:00:00" and s["notAfter"] == "2026-12-12 23:59:59" and s["dayOfWeek"] == "1"


def test_audio_is_not_a_slide():
    with pytest.raises(ConnectError, match="background music"):
        new_slide({"id": "a", "name": "tune.mp3", "mime": "audio/mpeg", "state": "READY"})
