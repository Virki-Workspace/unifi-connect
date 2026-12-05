# Home Assistant integration: UniFi Connect Signage (unofficial)

> **Unofficial.** Not affiliated with or endorsed by Ubiquiti Inc. UniFi and UniFi Connect are trademarks of
> Ubiquiti Inc. The Connect API is undocumented and can change with any update. Use at your own risk; no
> warranty. See [DISCLAIMER.md](../DISCLAIMER.md).

The integration talks to UniFi Connect on your console directly. It needs no MQTT, add-on or bridge.

## Install and update with HACS

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration) [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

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
| Current content | sensor | name of the assigned playlist or layout; attributes: kind, id, mode, orientation, screen fit, and for a playlist `slides` (position, name, type, duration, state, `thumb` and `url`: links that open the slide's picture and the image or clip itself), `slide_count`, `total_seconds` |
| Content image | image | first slide of the assigned playlist; for a screen in web or YouTube mode a card with the address (layouts have no picture in the API) |
| Schedule | calendar | when Connect automations switch this screen, and to what (see below) |
| Next switch | sensor | time of the next scheduled switch; attributes: automation, `switches_to` |
| Groups | sensor | the Connect groups the screen is in; attribute `groups` with id and name |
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
- `unifi_connect_signage.add_to_group` / `remove_from_group`: put screens in a Connect group or take them out, by
  group name or id. The other screens in the group stay (Connect replaces the whole list, so the integration always
  sends the complete list).
- `unifi_connect_signage.create_group`: a new group, optionally with screens.
- `unifi_connect_signage.group_action`: one action on every screen of a group, e.g. `display_off` or `volume`.
- `unifi_connect_signage.schedule_content`: show a playlist or layout on screens (or a whole group) at a time,
  every day from a start to an end date, optionally putting another one back the day after. It makes a Connect
  automation named `Event: <name>`. Example:

  ```yaml
  action: unifi_connect_signage.schedule_content
  data:
    name: Open day
    content: "Layout: Welcome"
    start_date: "2026-12-10"
    time: "08:00:00"
    group: Hall 1
    back_to: Standing playlist
  ```

- `unifi_connect_signage.get_schedule` (read only, returns data): the coming switches, per screen in words, and
  the automations that only run by hand.
- `unifi_connect_signage.get_overview` (read only, returns data): every screen with online state, what it shows,
  its groups and its next switch, and every group with its screens.

## Editing playlists, media and automations

What the Connect app does with playlists, media, folders and automations can also be done from Home Assistant:
with the actions below, from scripts and automations, or with the **editor card** on a dashboard. Not here: the
layout canvas (edit layouts in the Connect app) and slide transitions (the Connect app does not offer them either;
every slide keeps the transition it has).

### Editor card

The integration loads the card itself; there is no resource to add. Add a card to a dashboard:

```yaml
type: custom:unifi-connect-editor-card
# playlist: Welcome      # optional: open this playlist first
# lock: true             # optional, with playlist: only this playlist, no rename or delete
# tabs: [playlists, automations, media]
```

- **Playlists**: every slide with its picture, its duration in seconds, the sound of a video, arrows to move it and
  a cross to take it out. Add a slide from the media library, give all images the same duration, then **Save**.
  Nothing changes in Connect until you save. Rename, copy, make or delete a playlist under the fold-out.
- **Automations**: on or off, the time, the days (or the date of a one-off), what it shows or *Screen off*, then
  **Save**. *Run now* starts it straight away.
- **Media**: upload a file that is in Home Assistant (for example `/media/posters/welcome.png`), optionally into a
  playlist; rename or delete media.

The card speaks Dutch when your Home Assistant profile is in Dutch, otherwise English.

### Actions

| Action | What it does |
|---|---|
| `edit_slide` | duration, sound or place of one slide (`position` counts from 1) |
| `add_slide` / `remove_slide` | put media in a playlist, or take a slide out (the media stays) |
| `set_slides` | all slides at once, in order: a list of `media`, `duration`, `mute` |
| `edit_playlist` | rename, give every image the same `image_duration`, or set `background_music` (a sound file, or `none`) |
| `create_playlist` / `duplicate_playlist` / `delete_playlist` | a new playlist, a copy, or remove one |
| `upload_media` | a file from Home Assistant to the media library, optionally into a playlist |
| `rename_media` / `delete_media` / `move_to_folder` | manage the media library |
| `create_folder` / `rename_folder` / `delete_folder` | manage folders |
| `edit_automation` / `delete_automation` | change or remove a Connect automation |
| `get_library` | read only: playlists with slides, media, folders and automations |

Playlists, media, folders and automations are found by name (case does not matter) or by id. Example:

```yaml
action: unifi_connect_signage.edit_slide
data:
  playlist: Welcome
  position: 2
  duration: 12
```

```yaml
action: unifi_connect_signage.edit_automation
data:
  automation: Power on weekdays
  time: "07:00:00"
  days: [mon, tue, wed, thu, fri]
```

Good to know:

- **Every edit starts from what is on the console now** and changes only what you asked. Changes made in the
  Connect app in the meantime stay.
- **A video slide plays as long as the clip.** Its duration cannot be set, as in the Connect app. Sound can be
  switched on only for clips that have sound.
- **Safety**: a playlist that a screen shows or an automation uses is not deleted, nor is media that is still a slide
  or a folder that is not empty. Connect refuses an automation that switches the same screens at the same moment as
  another one; the action then says so.
- **Uploads** read files Home Assistant may read: `/media` and folders in `allowlist_external_dirs`. The action waits
  until Connect has checked the file and reports it when Connect could not use it.

## Schedule

Connect automations are **switch moments**: at 08:00 a screen changes to a playlist and keeps it until the next
switch. The Schedule calendar shows each switch as a short event (15 minutes) named after what the screen switches
to, with the automation in brackets. Disabled automations and automations without a schedule are not shown.
Times are in the console's time zone.

Days of the week: Connect stores them as numbers, 0 is Sunday (as in cron). The Connect web app hands them to its
own calendar in the same way, which is how we checked this.

## Slides you can open

The slide list of *Current content* has two links per slide: `thumb` (a small picture) and `url` (the image or
video clip itself). Home Assistant passes the file through from the console, so it opens without logging in to the
console. The links are signed and stay valid for a day; they are renewed automatically. A markdown card can show
them, for example as a table with a small picture per slide (see [dashboard-example.yaml](dashboard-example.yaml)).

## Websites

There is no screenshot of a website either. For a screen in web or YouTube mode the content image shows a card with
the address, and the **Website** text entity holds the address so a dashboard can link to it.

## For AI assistants

- Home Assistant's own assistant (Assist, also with an AI model) sees the entities you expose: what each screen
  shows, its display switch, volume, content list, schedule calendar and next switch. Expose the ones you want it to
  use under *Settings › Voice assistants › Expose*.
- `get_overview` and `get_schedule` return everything in one answer, in plain words. They suit AI tools that can
  call Home Assistant actions (for example through an MCP server for Home Assistant), and scripts.
- Every action has a name and a description of each field, in English and Dutch.
- `device_action` and `group_action` take raw Connect arguments; for those, the MCP server in this repository is
  the better route, because it shows each action's argument schema and asks for confirmation before any change.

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

- Layouts are edited in the Connect app; here you can show, schedule and delete them, not change the canvas.
- The Content list holds every playlist and layout on the console. With hundreds of them the list is long;
  a filter by folder may come in a later version.
- Layouts have no picture in the API, so the content image stays empty for a screen that shows a layout.
