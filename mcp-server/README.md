# UniFi Connect MCP server (unofficial)

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant manage **UniFi Connect** digital
signage: screens, groups, folders, media, playlists, layouts, fonts and automations.

> **Unofficial.** Not affiliated with or endorsed by Ubiquiti Inc. UniFi and UniFi Connect are trademarks of
> Ubiquiti Inc. The Connect API is undocumented and can change with any update. Use at your own risk; no
> warranty. See [DISCLAIMER.md](../DISCLAIMER.md).

## Safety: preview first, then yes

- **Reading** runs at once.
- **Every change** is two steps. The first call returns a preview and a one-time `confirm_token`. The change
  only happens when the same call is made again with that token, valid for 15 minutes and only for exactly
  the same arguments. The assistant is told to show the preview and wait for your explicit yes.
- Changes are written to `changes.jsonl` in the state folder and never retried automatically. If Connect
  answers with a server error, the tool says the outcome is unknown and asks to read the state first.
- `connect_automation` refuses an automation whose screen settings leave out `display`, because Connect
  would silently drop the whole setting (see [pitfalls](../docs/API.md#pitfalls-we-hit)).

## Install

```bash
pip install "git+https://github.com/Virki-Workspace/unifi-connect"
```

Update later with the same command plus `--upgrade`.

## Configure

| Variable | Meaning |
|---|---|
| `UNIFI_CONNECT_HOST` | console address, e.g. `192.0.2.10` |
| `UNIFI_CONNECT_USERNAME` | local UniFi OS account with rights on Connect only |
| `UNIFI_CONNECT_PASSWORD` or `UNIFI_CONNECT_PASSWORD_FILE` | its password, or a file that holds it |
| `UNIFI_CONNECT_VERIFY_SSL` | `true` to check the console certificate (default `false`) |
| `UNIFI_CONNECT_STATE_DIR` | where the change log goes (default `~/.local/state/unifi-connect-mcp`) |
| `UNIFI_CONNECT_MCP_TOKEN` | only for `--http`: the bearer token clients must send |

### Claude Desktop / Claude Code (stdio)

```json
{
  "mcpServers": {
    "unifi-connect": {
      "command": "unifi-connect-mcp",
      "env": {
        "UNIFI_CONNECT_HOST": "192.0.2.10",
        "UNIFI_CONNECT_USERNAME": "signage",
        "UNIFI_CONNECT_PASSWORD_FILE": "/path/to/password-file"
      }
    }
  }
}
```

### HTTP

```bash
UNIFI_CONNECT_MCP_TOKEN=$(openssl rand -hex 24) unifi-connect-mcp --http --host 127.0.0.1 --port 8765
```

The server listens on `127.0.0.1` by default and refuses every request without
`Authorization: Bearer <token>`. Put it behind your own reverse proxy and authentication before you expose it.

## Tools

| Tool | What it does |
|---|---|
| `connect_overview` | screens with online state and current content; groups, folders, playlists, layouts, automations |
| `connect_devices`, `connect_device_actions` | all screens in full; the actions one screen supports |
| `connect_schedule` | the coming switches from automations, in plain terms (read only) |
| `connect_groups` | groups with their screens |
| `connect_folders`, `connect_media`, `connect_playlists`, `connect_layouts`, `connect_fonts`, `connect_automations` | lists |
| `connect_device_action` | run an action on screens or a group (display on/off, play, play_layout, volume, reboot, ...) |
| `connect_device_update` | change a screen's name or settings |
| `connect_group`, `connect_folder` | create, rename, move, delete |
| `connect_media_upload`, `connect_media_change` | upload from an https link or base64; rename, move, delete |
| `connect_playlist`, `connect_layout`, `connect_font` | create and edit playlists and layouts; upload fonts |
| `connect_automation`, `connect_schedule_event` | automations; one call to show content during an event and put the standing playlist back afterwards |
| `connect_api` | any other API call (GET at once, everything else with a preview). Secrets in answers (such as the screen adoption password in `configs/info`) are masked |
| `recent_changes` | the change log |

## Client

The server uses `unifi_connect_client`, an async client that is installed with it and also ships inside the
Home Assistant integration:

```python
from unifi_connect_client import ConnectClient

async with ConnectClient("192.0.2.10", "signage", password) as c:
    for d in await c.devices():
        print(d["name"], d["online"])
```
