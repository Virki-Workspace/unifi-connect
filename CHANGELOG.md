# Changelog

## 0.4.5

### Changed
- Home Assistant integration: the square icon now has the word "Connect" under the UniFi mark, so it reads as UniFi
  Connect and not as UniFi in general.

## 0.4.4

### Changed
- Home Assistant integration: the icon and logo now show UniFi Connect, so it is clear at a glance what the
  integration is for. The icon comes from the Home Assistant brands repository; the logo puts the UniFi wordmark from
  there next to the word "Connect", with a version for dark themes. UniFi and UniFi Connect are trademarks of
  Ubiquiti Inc.; see DISCLAIMER.md.

## 0.4.3

### Changed
- Editor card, Automations tab: the on/off switch is easier to read in every theme. It is filled green when on and
  an outline when off, with "On" or "Off" written under it, instead of following the theme's switch colours (some
  themes use two close greys). Placeholder text in search fields is easier to read on dark themes.

## 0.4.2

### Changed
- Editor card, Automations tab: easier to read and use. Automations are grouped into planned, recurring, started by
  hand and past (past ones folded away), and each shows when it runs in plain words ("Weekdays · 07:30"), what it
  shows and on how many screens. A switch turns an automation on or off straight away. Click an automation to change
  its time, days or date and what it shows; days are buttons with shortcuts for weekdays, every day and weekend.
  Only what you changed is sent. A search box finds automations by name, content or screen.

## 0.4.1

### Fixed
- A playlist or automation that was made or renamed a moment ago is now found at once by the next action. Before,
  Home Assistant could hold back the refresh for a few seconds, so the new name was not known yet.
- Editor card: long lists of content in the automation editor no longer run off the screen.

Found in the first live test on a console (test folder and playlist, removed afterwards).

## 0.4.0

### Added
- **Edit playlists from Home Assistant**: change how long a slide shows, its sound and its place; add and remove
  slides; give every image the same duration; rename, copy, create and delete playlists. Actions `edit_slide`,
  `add_slide`, `remove_slide`, `set_slides`, `edit_playlist`, `create_playlist`, `duplicate_playlist`,
  `delete_playlist`.
- **Media and folders**: upload an image or video from Home Assistant (a file in `/media` or another allowed
  folder), optionally straight into a playlist; rename, move and delete media; create, rename and delete folders.
- **Background music** for a playlist: set a sound file or remove it.
- **Edit automations**: turn them on or off, change the time, the days or the date, what they show (or screen off)
  and which screens they switch. Delete automations.
- **Editor card** (`custom:unifi-connect-editor-card`), loaded by the integration itself: edit slides, automations and
  media on a dashboard, in English or Dutch.
- **Get library** action (read only): playlists with slides, media, folders and automations, for the card, scripts
  and AI assistants.
- Safety: every edit reads the current state from the console first and changes only what was asked; a playlist
  that is in use, media that is a slide and folders that are not empty are not deleted.

### Changed
- Days of the week in schedules are now verified: 0 is Sunday, as the Connect web app reads them.

### Fixed
- MCP `connect_playlist` with op `set` sent background music as a whole object; Connect wants its media id.
- MCP `connect_playlist` with op `set`: slides kept as they were got the slide's own id instead of the media id, and
  a new slide got transition `"none"`; Connect wants the media id and the number `-1`.


## 0.3.1

### Fixed
- Two action field descriptions broke the Home Assistant translation check (hassfest): no more curly braces or
  angle brackets in them. No change in behaviour.

## 0.3.0

### Added
- **Schedule** calendar per screen: when Connect automations switch it, and to what. Plus a **Next switch** sensor.
- **Groups** sensor per screen, and actions to add screens to a group, take them out, create a group and run an
  action on a whole group.
- **Schedule content** action: show a playlist or layout on screens or a group at a set time from a start to an end
  date, optionally putting another one back afterwards.
- **Get schedule** and **Get overview** actions (read only, return data), for dashboards, scripts and AI assistants.
- **Slides you can open**: every slide in the slide list has a link to its picture and to the image or clip itself,
  passed through Home Assistant (signed links, valid for a day).
- **Website preview**: a screen in web or YouTube mode shows a card with the address as its content image.
- MCP: `connect_schedule` (coming switches); `connect_groups` lists the screens of each group.

### Fixed
- Secrets that the console sends in `configs/info` (such as the password screens use to adopt) are no longer kept
  by the integration and are masked in every MCP answer.
- MCP `connect_schedule_event` with a group found no screens: groups do not list their members; they now come from
  the screens.


## 0.2.6

### Added
- **Website** per screen: type an address to show that page (web mode).
- **Screen resolution** (diagnostic): the output resolution the player reports over HDMI, with the HDMI setting
  and whether the TV supports CEC. Connect does not report the make or model of the screen.

## 0.2.5

### Added
- *Current content* lists the slides of the playlist as attributes: position, name, type, duration and state
  (`READY` or `FAILED`), plus `slide_count` and `total_seconds`. A dashboard can show what comes next on a screen.

## 0.2.4

### Fixed
- The content image follows the screen: a landscape screen shows the landscape picture and a portrait screen the
  portrait one, in the screen's own fit (Connect keeps several thumbnails per slide; the largest was used before).

## 0.2.3

### Fixed
- Unnamed playlists are recognised: Connect gives the playlists it makes by itself (type `MEDIA`) their own id as
  name. They are now named after their first slide and hidden as intended.

## 0.2.2

From the first install on a console with 16 screens and about 400 playlists.

### Added
- Option **Hide unnamed playlists** (on by default): the unnamed one-image playlists Connect makes by itself no longer
  fill the Content list; the one a screen plays stays visible.
- Unnamed playlists are named after their first slide ("Welcome.png (one slide)") instead of showing their id.
- The set-up screen and the README say to leave *Check the console certificate* off (self-signed certificate).

## 0.2.1

### Fixed
- Option names of Mode and Orientation are lower case (`digital_signage`, `portrait_prim`), as Home Assistant's
  translations require; the check *hassfest* passes again. The values sent to Connect are unchanged.

## 0.2.0

### Added
- **DEVELOPERS.md**: our research in full. How we found the API, every endpoint, the data model, every screen action
  with its arguments, what we learned, and advice for building your own MCP server or integration.
- Home Assistant: per screen **Orientation**, **Screen fit** and **HDMI resolution** (allowed values come from
  Connect), and switches **Turn TV on/off (CEC)**. Names of the options in English and Dutch.
- MCP: `connect_device_actions` gives each action with the JSON schema of its arguments.
- An *Open in HACS* button in the README; updates show under *Settings › Updates*.

### Fixed
- Actions on a whole group now use the group's own action id (a group action has a different id than the same
  action on one screen).
- The Mode select offers only the modes the switch action accepts.

## 0.1.0

First public release.

- API notes for UniFi Connect: what is known, what is verified, and the pitfalls (shadow without `display`, folder id
  for new playlists, offline screens miss automations, `PROCESSING_FAILED` media, argument keys at firmware 1.6.4).
- Async Python client shared by the MCP server and the Home Assistant integration.
- MCP server: everything readable, every change with a preview and a one-time confirmation; stdio, or HTTP with a token.
- Home Assistant integration: per screen online, display, content (playlist or layout), current content and its image,
  volume, mode, restart, locate, reload website; actions for any screen action and to run a Connect automation.
  The content list follows Connect at once when a screen plays a playlist made or renamed elsewhere.
