# Changelog

## 0.1.0

First public release.

- API notes for UniFi Connect: what is known, what is verified, and the pitfalls (shadow without `display`, folder id
  for new playlists, offline screens miss automations, `PROCESSING_FAILED` media, argument keys at firmware 1.6.4).
- Async Python client shared by the MCP server and the Home Assistant integration.
- MCP server: everything readable, every change with a preview and a one-time confirmation; stdio, or HTTP with a token.
- Home Assistant integration: per screen online, display, content (playlist or layout), current content and its image,
  volume, mode, restart, locate, reload website; actions for any screen action and to run a Connect automation.
  The content list follows Connect at once when a screen plays a playlist made or renamed elsewhere.
