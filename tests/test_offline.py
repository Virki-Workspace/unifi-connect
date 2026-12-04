"""Offline tests with synthetic data (no console needed)."""

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "unifi_connect_client", ROOT / "custom_components/unifi_connect_signage/client/__init__.py")
client = importlib.util.module_from_spec(spec)
sys.modules["unifi_connect_client"] = client
spec.loader.exec_module(client)

DEVICE = {
    "id": "dev-1", "name": "Screen A", "online": True,
    "type": {"supportedActions": [{"id": "type-play", "name": "play"}, {"id": "type-vol", "name": "volume"}],
             "category": {"supportedActions": [{"id": "cat-play", "name": "play"}, {"id": "cat-x", "name": "extra"}]}},
    "shadow": {"display": True, "mode": "digitalSignage", "subMode": "playlist", "playlistId": "pl-1"},
}


def test_type_level_action_ids_win():
    acts = client.supported_actions(DEVICE)
    assert acts["play"]["id"] == "type-play"
    assert acts["extra"]["id"] == "cat-x"


def test_content_of():
    assert client.content_of(DEVICE) == ("playlist", "pl-1")
    lay = {"shadow": {"subMode": "layout", "layoutId": "lay-1", "playlistId": "pl-1"}}
    assert client.content_of(lay) == ("layout", "lay-1")
    assert client.content_of({"shadow": {"mode": "web"}}) == (None, None)


def test_rows():
    assert client.rows({"err": None, "data": [1, 2]}) == [1, 2]
    assert client.rows([3]) == [3]
    assert client.rows(None) == []


def test_device_action_body():
    sent = {}

    class Fake(client.ConnectClient):
        async def change(self, method, path, json_body=None, **kw):
            sent.update(method=method, path=path, body=json_body)
            return {"ok": True}

    c = Fake("https://192.0.2.10/", "u", "p")
    assert c.host == "192.0.2.10"
    asyncio.run(c.device_action(DEVICE, "volume", {"value": 5}))
    assert sent == {"method": "PATCH", "path": "/devices/dev-1/status",
                    "body": {"id": "type-vol", "name": "volume", "args": {"value": 5}}}
    with pytest.raises(client.ConnectError):
        asyncio.run(c.device_action(DEVICE, "reboot"))


def test_gate_needs_same_arguments():
    pytest.importorskip("mcp")
    sys.path.insert(0, str(ROOT / "mcp-server"))
    from unifi_connect_mcp import server
    from mcp.server.mcpserver.exceptions import ToolError
    preview = server.gate("t", {"a": 1}, None, "x")
    tok = preview["next"].split('confirm_token="')[1].split('"')[0]
    with pytest.raises(ToolError):
        server.gate("t", {"a": 2}, tok, "x")
    preview = server.gate("t", {"a": 1}, None, "x")
    tok = preview["next"].split('confirm_token="')[1].split('"')[0]
    assert server.gate("t", {"a": 1}, tok, "x") is None
    with pytest.raises(ToolError):
        server.gate("t", {"a": 1}, tok, "x")  # one-time


def test_group_action_uses_group_id_and_schemas():
    sent = {}

    class Fake(client.ConnectClient):
        async def change(self, method, path, json_body=None, **kw):
            sent.update(path=path, body=json_body)

    group = {"id": "g-1", "name": "All", "supportedActions": [
        {"id": "group-vol", "name": "volume", "args": {"properties": {"value": {"type": "number", "maximum": 40}}}}]}
    asyncio.run(Fake("192.0.2.10", "u", "p").group_action(group, "volume", {"value": 3}))
    assert sent == {"path": "/devices/status?group=g-1", "body": {"id": "group-vol", "name": "volume", "args": {"value": 3}}}
    assert client.action_schemas([group])["volume"]["properties"]["value"]["maximum"] == 40


def test_thumbnail_follows_screen_shape():
    thumbs = [{"path": "/plain", "pixelSize": ""}, {"path": "/p-fit", "pixelSize": "800x1280", "screenFit": "fit"},
              {"path": "/p-fill", "pixelSize": "800x1280", "screenFit": "fill"}]
    landscape = {"shadow": {"rotate": "landscapePrim", "signageScreenFit": "fit"}}
    portrait = {"shadow": {"rotate": "portraitSec", "signageScreenFit": "fill"}}
    assert client.pick_thumbnails(thumbs, landscape)[0]["path"] == "/plain"
    assert client.pick_thumbnails(thumbs, portrait)[0]["path"] == "/p-fill"


def test_redact_and_safe_info():
    info = {"consoleName": "C", "devicePassword": "x", "payment": {"worldpay": {"accountToken": "y"}}, "timezone": "Europe/Amsterdam"}
    r = client.redact(info)
    assert r["devicePassword"] == "***" and r["payment"]["worldpay"] == "***" and r["consoleName"] == "C"
    assert "devicePassword" not in client.SAFE_INFO_KEYS and "payment" not in client.SAFE_INFO_KEYS


def test_members_of_and_replace_list():
    devs = [{"id": "a", "groups": [{"id": "g1", "name": "Hall"}]}, {"id": "b", "groups": [{"id": "g1"}, {"id": "g2"}]},
            {"id": "c", "groups": []}]
    assert client.members_of(devs, "g1") == ["a", "b"]
    assert client.members_of({d["id"]: d for d in devs}, "g2") == ["b"]


def test_schedule_runs_one_off_and_daily():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Amsterdam")
    start = datetime(2026, 11, 17, tzinfo=timezone.utc)
    end = datetime(2026, 11, 21, tzinfo=timezone.utc)
    one = {"minute": 0, "hour": 17, "repeatFor": 1, "notBefore": "2026-11-18 00:00:00", "notAfter": "2026-11-18 23:59:59"}
    runs = client.schedule_runs(one, start, end, tz)
    assert [r.isoformat() for r in runs] == ["2026-11-18T17:00:00+01:00"]
    daily = {"minute": 30, "hour": 7, "dayOfWeek": "0,1,2,3,4,5,6"}
    assert len(client.schedule_runs(daily, start, end, tz)) == 4
    # cron style (assumed): 1 = Monday. 2026-11-16 is a Monday.
    monday = {"minute": 0, "hour": 9, "dayOfWeek": "1"}
    got = client.schedule_runs(monday, datetime(2026, 11, 15, tzinfo=timezone.utc), datetime(2026, 11, 22, tzinfo=timezone.utc), tz)
    assert [r.date().isoformat() for r in got] == ["2026-11-16"]


def test_automation_runs_filters():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Amsterdam")
    autos = [
        {"id": "1", "name": "On", "enabled": True, "events": {"schedules": [{"hour": 8, "minute": 0}]},
         "actions": {"devices": [{"device": "a", "shadow": {"display": True}}]}},
        {"id": "2", "name": "Off", "enabled": False, "events": {"schedules": [{"hour": 22, "minute": 0}]},
         "actions": {"devices": [{"device": "a", "shadow": {"display": False}}]}},
        {"id": "3", "name": "Manual", "enabled": True, "events": {"schedules": []},
         "actions": {"devices": [{"device": "a", "shadow": {}}]}},
        {"id": "4", "name": "Other", "enabled": True, "events": {"schedules": [{"hour": 9, "minute": 0}]},
         "actions": {"devices": [{"device": "b", "shadow": {}}]}},
    ]
    s, e = datetime(2026, 12, 4, tzinfo=timezone.utc), datetime(2026, 12, 5, tzinfo=timezone.utc)
    names = [r["name"] for r in client.automation_runs(autos, s, e, tz, device_id="a")]
    assert names == ["On"]
    assert [r["name"] for r in client.automation_runs(autos, s, e, tz)] == ["On", "Other"]


def test_event_automation_always_sends_display():
    from datetime import date
    a = client.event_automation("Event: X", ["a", "a", "b"], date(2026, 12, 1), date(2026, 12, 2), 8, 0, playlist_id="pl")
    devs = a["actions"]["devices"]
    assert [d["device"] for d in devs] == ["a", "b"]
    assert devs[0]["shadow"]["display"] is True and devs[0]["shadow"]["playlistId"] == "pl"
    assert a["events"]["schedules"][0]["notAfter"] == "2026-12-02 23:59:59"
    with pytest.raises(client.ConnectError):
        client.event_automation("x", ["a"], date(2026, 12, 2), date(2026, 12, 1), 8, 0, playlist_id="pl")
