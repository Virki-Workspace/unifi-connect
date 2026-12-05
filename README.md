# UniFi Connect tools (unofficial)

*English · [Nederlands](README.nl.md) · [Español](README.es.md)*

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

Open-source tools for **digital signage on [UniFi Connect](https://ui.com/connect)** screens such as the
Display Cast Pro: API notes, an async Python client, an MCP server for AI assistants, and a Home Assistant
integration.

> **Unofficial.** Not affiliated with, endorsed by or supported by Ubiquiti Inc. UniFi, UniFi Connect and
> Display Cast are trademarks of Ubiquiti Inc. No Ubiquiti code is included; the integration's icon and logo show the
> UniFi Connect mark only to identify the product. The Connect API is undocumented and can change with any update.
> Use at your own risk; no warranty. See [DISCLAIMER.md](DISCLAIMER.md).

Ubiquiti has no public API for UniFi Connect. Existing community integrations focus on controlling the
screen itself. These tools add the signage side: playlists, layouts, media, folders, groups and automations, and a
picture of what each screen is set to show.

| Part | What it does | Docs |
|---|---|---|
| [`DEVELOPERS.md`](DEVELOPERS.md) | Our research: how we found the API, every endpoint, the data model, every screen action with its arguments, lessons, and advice for building your own MCP server or integration | |
| [`docs/API.md`](docs/API.md) | Short reference of the Connect API, what we verified, and the pitfalls we hit | |
| `unifi_connect_client` | Async client (aiohttp) that the other two parts share | [client](custom_components/unifi_connect_signage/client/__init__.py) |
| [`mcp-server/`](mcp-server/) | MCP server: read everything, change anything with a preview first | [README](mcp-server/README.md) |
| [`custom_components/unifi_connect_signage`](custom_components/unifi_connect_signage) | Home Assistant integration, installable with HACS: screens, schedule, and editing of playlists, media, folders and automations with a dashboard card | [docs](docs/home-assistant.md) |

## What you need

- A UniFi OS console with the UniFi Connect application and one or more Connect screens.
- A **local UniFi OS account** with rights on Connect only. Do not use your owner account.
- Network access from where the tool runs to the console (HTTPS).

## Home Assistant, short version

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration) [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

The first button opens this repository in the Marketplace of your own Home Assistant (2026.11 and later); the second does the same in HACS on older versions. Both go through my.home-assistant.io. Or by hand:

1. HACS › three dots › *Custom repositories* › add this repository as type *Integration*.
2. Install **UniFi Connect Signage (unofficial)** and restart Home Assistant.
3. *Settings › Devices & services › Add integration* › UniFi Connect Signage, and enter the console address
   and the Connect-only account. **Leave *Check the console certificate* off**: consoles use a self-signed
   certificate, and the connection fails when it is on.

**Updates:** every new release on GitHub shows up in Home Assistant under *Settings › Updates* (through HACS, called
*Marketplace* in recent versions). Click *Install*, then restart Home Assistant. Details, entities and a tile dashboard: [docs/home-assistant.md](docs/home-assistant.md).

**By hand:** copy the folder `custom_components/unifi_connect_signage` (with its `client` subfolder) into the
`custom_components` folder of your Home Assistant configuration, restart, and add the integration as in step 3.

## MCP server, short version

```bash
pip install "git+https://github.com/Virki-Workspace/unifi-connect"
UNIFI_CONNECT_HOST=192.0.2.10 UNIFI_CONNECT_USERNAME=signage UNIFI_CONNECT_PASSWORD_FILE=~/.connect-pw unifi-connect-mcp
```

See [mcp-server/README.md](mcp-server/README.md).

## Credits

This builds on the work of others who looked at UniFi Connect before us: iamslan, danielsza and renssies (Home
Assistant integrations) and sirkirby (UniFi MCP). See [CREDITS.md](CREDITS.md). Thank you.

## Contributing

Issues and pull requests are welcome, especially results from other screen models and firmware versions.
Please never post console addresses, account names or screenshots with private content.

See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## Licence

[MIT](LICENSE), © 2026 Virki.
