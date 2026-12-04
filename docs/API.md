# UniFi Connect API notes (unofficial)

> **Unofficial.** Ubiquiti publishes no API for UniFi Connect, and none of this is supported by
> Ubiquiti. It was worked out from the requests the Connect web app makes, and from use on a
> real console. Paths and bodies can change with any Connect update. Use at your own risk.

Written against Connect web app **3.24.27** and backend **3.24.28** on a UniFi OS console, with
Display Cast Pro screens. Each item is marked:

- **verified**: used in production;
- **seen**: read from the web app or from other open-source work, not yet tested by us.

## Login and base path

- Log in with a **local UniFi OS account**: `POST https://<console>/api/auth/login` with
  `{"username", "password", "token": "", "rememberMe": false}`. This sets a session cookie and
  returns an `X-Csrf-Token` (or `X-Updated-Csrf-Token`) header. **verified**
- Every later request goes to `https://<console>/proxy/connect/api/v2/<resource>` with the
  cookie and the header `X-Csrf-Token`. When a response carries `X-Updated-Csrf-Token`, use the
  new value from then on. **verified**
- On a `401`, log in again once and repeat the request. **verified**
- Give the account rights on **Connect only**. An API key for the UniFi Network application does
  not open Connect (you get `401`). **verified**
- Consoles ship a self-signed certificate. **verified**
- Answers usually look like `{"err": null, "type": "collection"|"single", "data": ...}`. **verified**

## Resources

| Resource | Calls | Status |
|---|---|---|
| `configs/info` | `GET`: console name, Connect version (`connectBackend`, `connectFrontend`), time zone, size limits. Also holds secrets (`devicePassword`, payment settings): filter it | verified |
| `devices` | `GET ?shadow=true`: every device with its settings in `shadow` | verified |
| `devices/{id}` | `PUT`: name and settings | seen |
| `devices/{id}/status` | `PATCH {id, name, args}`: run an action on one screen (see below) | verified |
| `devices/status?group={id}` | `PATCH`: the same action on every screen of a group | seen |
| `groups` | `GET`, `POST {name, logo, classifications, type: "LOCATION"}`, `PUT /{id}`, `PUT /{id}/devices {devices, zones, keypads}`, `DELETE /{id}` | verified (GET, PUT devices) |
| `folders` | `GET`, `POST {name, parent}`, `PATCH /{id} {name}`, `POST /{id} {media, playlists, layouts, folders}` (move into), `POST /delete {folderIds}` | GET, POST, move verified |
| `assets/media` | `GET`: media with `state`, `thumbnails[]`, `path` | verified |
| `assets` | upload with TUS 1.0 (see below); `PATCH /{id} {name}`; `DELETE /{id}?service=media` | verified (upload) |
| `playlists` | `GET`, `POST {folderId, name}`, `PUT /{id} {name, bgm, contents: [{id, mute, duration, transition}]}` (`id` is the **media** id, not the slide's own id; `transition` is a number, `-1` on every slide seen; send a number), `PATCH /{id} {name}`, `DELETE /{id}` | verified |
| `layouts` | `GET`; `POST`/`PUT /{id}` as multipart with a `data` part holding `{page, folderId}`; `PATCH /{id} {page: {layout: name}}`; `DELETE /{id}` | GET verified, writes seen |
| `layouts/fonts` | `GET`, `POST` multipart `file`, `DELETE /{id}` | seen |
| `automation` | `GET`, `POST ?force=false`, `PUT /{id}?force=`, `POST /{id}` (run now), `DELETE /{id}` | verified |
| `download/...` | thumbnails: `GET /download/thumbnails/{id}?service=media` (paths are in `asset.thumbnails[].path`; one plain thumbnail without `pixelSize` in the asset's own shape, plus one per screen shape and `screenFit` it was rendered for, e.g. `800x1280` fit); original file: the asset `path` | verified |

Layout elements on the canvas: `image`, `video`, `playlist`, `unsplash`, `rect`, `audio`, `overlay`,
`text`, `datetime` (clock), `ticker`. In `GET layouts` the page sits under `metadata.page`; its name
is `metadata.page.layout`. `GET layouts` gives no thumbnail, so tools cannot show a picture of a layout.

## Screen actions

`PATCH devices/{id}/status` with `{"id": <action id>, "name": <action name>, "args": {...}}`.

- Take the action id **from the device itself**: `type.supportedActions[]` lists `{id, name}`.
  Some firmware also has `type.category.supportedActions`. Where both exist, the `type`-level id is
  the one that worked for us. Never hard-code ids: they differ per model and can change with firmware.
- Display Cast Pro actions: `display_on`, `display_off`, `switch`, `rotate`, `volume`, `play`,
  `play_layout`, `stop`, `reboot`, `start_locating`, `stop_locating`, `load_website`,
  `refresh_website`, `enable_auto_reload`, `disable_auto_reload`, `cec_auto_on`, `cec_auto_off`,
  `signage_screen_fit`, `set_hdmi_resolution`, `load_youtube`, `fw update`.

| Action | Arguments | Status |
|---|---|---|
| `display_on`, `display_off`, `reboot`, `start_locating`, `stop_locating`, `refresh_website`, `enable_/disable_auto_reload`, `stop` | none | verified (first five) |
| `play` | `{"playlistId": "..."}` | verified |
| `play_layout` | `{"layoutId": "..."}` | verified |
| `volume` | `{"value": 0-40}` on a Display Cast Pro | verified |
| `switch` | `{"mode": "digitalSignage" \| "web" \| "youtube"}` | schema from Connect |
| `rotate` | `{"scale": "portraitPrim" \| "portraitSec" \| "landscapePrim" \| "landscapeSec"}` | schema from Connect |
| `signage_screen_fit` | `{"value": "fit" \| "fill"}` | schema from Connect |
| `set_hdmi_resolution` | `{"resolution": "1080p60" \| "2160p30" \| "auto"}` | schema from Connect |
| `cec_auto_on`, `cec_auto_off` | `{"enable": true \| false}` | schema from Connect |
| `load_website`, `load_youtube` | `{"url": "..."}` | schema from Connect |

**Where the argument keys come from:** `GET groups` lists each group's `supportedActions` with a full JSON schema of
the arguments (names, types, allowed values). A group action has its own id: use the group's id with
`PATCH devices/status?group={id}` and the screen's id with `PATCH devices/{id}/status`. More in
[DEVELOPERS.md](../DEVELOPERS.md).

**Argument keys changed at screen firmware 1.6.4** for some actions. Read the action from the
device each time, and test after a firmware update.

## Settings in `shadow`

`display`, `mode` (`digitalSignage`, `web`, ...), `subMode` (`playlist`, `layout`), `playlistId`,
`layoutId`, `playlistDigest`, `layoutDigest`, `rotate` (e.g. `portraitSec`), `signageScreenFit`,
`volume`, `brightness`, `hdmiRes`, `autoReload`, `autoRotate`, `cecAutoOn`, `cecAutoOff`,
`sleepMode`, `memorizePlaylist`, `currentHomePage`, `locating`. Top level: `online`, `ip`,
`firmwareVersion`, `lastBootTimestamp`, `groups[]`, `featureFlags` (volume range, modes, HDMI
resolutions), `extraInfo` (`maxVolume`, `maxBrightness`, `resolution`).

## Upload (TUS 1.0)

1. `POST assets` with an empty body and the headers `Tus-Resumable: 1.0.0`,
   `Upload-Length: <bytes>` and `Upload-Metadata`. The metadata is comma-separated `key base64(value)`
   pairs: `filename`, `digest` (md5 hex), `mime`, `service` (`media`), `deviceIds`, `folderId`.
2. Connect answers with a `Location` header (`.../api/v2/assets/upload/<id>`).
3. Send `PATCH` chunks to that path with `Upload-Offset` and
   `Content-Type: application/offset+octet-stream`. The web app uses chunks of 0.5–5 MB.
4. Connect then converts the file. Watch `state` in `assets/media`: `READY`, or
   **`FAILED`**. A failed item never plays, even when it is in a playlist.

Limits come from `configs/info` (`assets.maxSizeMB`). Media: jpg, png, gif, bmp, mp4, mp3, m4a,
wav. Fonts: ttf, otf, woff, woff2. **verified** (images and mp4)

## Automations

```json
{"name": "...", "icon": "default", "enabled": true,
 "events": {"schedules": [{"hour": 8, "minute": 0, "dayOfWeek": "0,1,2,3,4,5,6",
                            "notBefore": "2026-01-01 00:00:00", "notAfter": "2026-01-02 23:59:59"}]},
 "actions": {"devices": [{"device": "<device id>", "options": {},
                          "shadow": {"display": true, "mode": "digitalSignage",
                                     "subMode": "playlist", "playlistId": "<id>"}}]}}
```

Dates come back as `YYYY-MM-DD HH:MM:SS`. One-off events have no `dayOfWeek`. Which `dayOfWeek` number is Sunday
is not verified (we assume 0, as in cron). Times are in the console's time zone. `schedules: []` means run by hand
only. **unverified** for weekday numbering.

`POST /automation/{id}` runs it straight away. A clash with another automation returns
`AUTOMATION_CONFLICT`; `?force=true` overrides it.

## Pitfalls we hit

1. **Leaving `display` out of an automation's `shadow` drops the whole shadow.** Always send
   `display` and `playlistId` (or `layoutId`).
2. **New playlists and folders need a folder id.** Use the root folder (the folder with
   `type: "ROOT"`, name `/`) when there is no other.
3. **Screens that are offline miss scheduled automations.** Nothing is queued: a screen that comes
   back later keeps its old content until something changes it. Check `online` after the scheduled
   time and run the automation again (`POST /automation/{id}`) for screens that missed it.
4. **Media can end in state `FAILED`.** Check the state after every upload. Re-encode video to
   1080p H.264 if a large file fails.
5. **Action argument keys changed at screen firmware 1.6.4.** See *Screen actions*.
6. A temporary automation (create, run, delete) is a reliable way to set several screens at once
   to a known state.
7. **`GET groups` does not list members, and `PUT groups/{id}/devices` replaces the whole list.** Membership is in
   each screen's `groups[]`; build the full list from there before you add or remove one screen.
8. **`configs/info` holds secrets** (`devicePassword`, payment settings). Filter it before you log or show it.
9. The Network application's API key does not work for Connect, and a full admin account is
   more than you need: make a local account with rights on Connect only.
10. **A video slide plays as long as its clip.** Its `duration` equals the clip length (`asset.metadata.duration`),
   give or take a second. `PUT playlists` replaces every slide: read the playlist, change it, send it all back.
11. **Schedules.** `dayOfWeek` is a comma list with 0 = Sunday (the web app hands it to its calendar as
    `daysOfWeek`). With `notBefore`/`notAfter` the days repeat between those dates; `repeatFor: 1` is a one-off on the
    `notBefore` day. **`bgm`** reads as a media object but is sent back as its media id, as the web app does.
12. The API has no screenshot. The "current content" you can show is the assigned playlist or
   layout and the first slide, not what the screen really displays.
