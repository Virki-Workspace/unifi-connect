# Home Assistant integration: UniFi Connect Signage (unofficial)

> **Unofficial.** Not affiliated with or endorsed by Ubiquiti Inc. UniFi and UniFi Connect are trademarks of
> Ubiquiti Inc. The Connect API is undocumented and can change with any update. Use at your own risk; no
> warranty. See [DISCLAIMER.md](../DISCLAIMER.md).

The integration talks to UniFi Connect on your console directly. It needs no MQTT, add-on or bridge.

## Install and update with HACS

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

1. HACS › three dots › *Custom repositories*: add `https://github.com/Virki-Workspace/unifi-connect` as type *Integration*.
2. Install **UniFi Connect Signage (unofficial)** and restart Home Assistant.
3. *Settings › Devices & services › Add integration* › *UniFi Connect Signage*. Enter the console address and a
   local UniFi OS account with rights on Connect only.

   **Leave *Check the console certificate* off.** UniFi OS consoles use a self-signed certificate; with the check on,
   the connection fails with "Cannot reach Connect". Turn it on only if you gave the console a certificate from a
   trusted authority.

HACS checks for new versions by itself and shows them under *Updates*. You can also open the repository in
HACS and choose *Update information*.

## What you get per screen

| Entity | Type | Notes |
|---|---|---|
| Online | binary sensor | connectivity |
| Display | switch | screen on or off |
| Content | select | every playlist and layout; choosing one shows it now |
| Current content | sensor | name of the assigned playlist or layout; attributes: kind, id, mode, orientation, screen fit, and for a playlist `slides` (position, name, type, duration, state), `slide_count`, `total_seconds` |
| Content image | image | first slide of the assigned playlist (layouts have no picture in the API) |
| Volume | number | range from the screen |
| Brightness | number | only on screens that offer a brightness action |
| Mode | select | signage, web, YouTube, as the screen accepts |
| Orientation, Screen fit, HDMI resolution | selects | allowed values come from Connect itself |
| Turn TV on (CEC), Turn TV off (CEC) | switches | switch the TV over HDMI-CEC together with the screen |
| Restart, Reload website | buttons | |
| Auto reload, Locate | switches | |
| Website | text | the page shown in web mode; setting it loads that page |
| Firmware, Last boot, IP address, Screen resolution | diagnostics | IP address is off by default; resolution as reported over HDMI (no screen make or model) |

Each screen's device page has a **Visit** link to that screen in the Connect web app on your console.

**The content image is not a screenshot.** The Connect API has none. It shows what Connect has set for the
screen. A screen that is offline or has its display off can show something else.

## Actions

- `unifi_connect_signage.device_action`: run any action a screen supports, with raw arguments. Example:

  ```yaml
  action: unifi_connect_signage.device_action
  data:
    device_id: <device id>
    action: volume
    args: {value: 20}
  ```

- `unifi_connect_signage.run_automation`: start a Connect automation now, by id or exact name. Useful to
  catch up screens that were offline at the scheduled time.

## Tile overview

A dashboard with one tile per screen: the content image, the name and the online state. Copy
[dashboard-example.yaml](dashboard-example.yaml) into a new dashboard (*Edit dashboard › Raw configuration
editor*) and replace the entity ids with yours. Add one card per screen.

## Good to know

- Screens that are offline miss what you change; nothing is queued.
- The integration reads screens every 30 seconds by default (*Configure* to change). Playlists and layouts
  are read every 5 minutes.
- After a Connect or screen firmware update, check that the controls still work. See [API.md](API.md).

## Options

*Settings › Devices & services › UniFi Connect Signage › Configure*:

- **Read the screens every … seconds** (default 30).
- **Hide unnamed playlists** (default on). Connect makes an unnamed playlist each time someone puts a single image on
  a screen in the app; a busy console has hundreds of them. They are hidden from the Content list, except the one a
  screen plays right now. When shown, they are named after their first slide, for example "Welcome.png (one slide)".

## Known limitations

- The Content list holds every playlist and layout on the console. With hundreds of them the list is long;
  a filter by folder may come in a later version.
- Layouts have no picture in the API, so the content image stays empty for a screen that shows a layout.
