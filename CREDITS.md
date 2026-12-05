# Credits and sources

The code here is our own, but it would have taken much longer without the people who looked at UniFi Connect before us.
Thank you. No code was copied from these projects; we read them for facts.

## Projects

- **iamslan/ha-unifi-connect** (MIT): the first Home Assistant integration for UniFi Connect. It shows the UniFi OS
  login, the device list with `shadow=true` and the device action call. https://github.com/iamslan/ha-unifi-connect
- **danielsza/ha-unifi-connect** (MIT, a fork of the above): reads action ids from the device at runtime instead of
  hard-coding them, and documents that argument keys changed at screen firmware 1.6.4.
  https://github.com/danielsza/ha-unifi-connect
- **renssies/ha-unifi-connect** (MIT): work aimed at the Display Cast Pro, with the `play {playlistId}` and
  `play_layout {layoutId}` arguments. https://github.com/renssies/ha-unifi-connect
- **sirkirby/unifi-mcp**: MCP servers for UniFi Network, Protect and Access; a model for safe AI access to UniFi.
  https://github.com/sirkirby/unifi-mcp

## Sources

- The UniFi Connect web app (version 3.24.27), read in the browser for the paths and bodies it sends.
- The TUS 1.0 resumable upload protocol (tus.io), which Connect uses for media uploads.
- The Home Assistant brands repository (github.com/home-assistant/brands), for the UniFi Connect icon and the UniFi
  wordmark used in the integration's logo. These are trademarks of Ubiquiti Inc., shown only to identify the product.

## Built and tested by

Virki, on a UniFi OS console with Connect 3.24 and sixteen Display Cast Pro screens (2026).
