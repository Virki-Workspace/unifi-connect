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
