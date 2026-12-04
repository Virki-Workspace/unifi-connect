# UniFi Connect for developers: what we found

> **Unofficial.** Ubiquiti publishes no API for UniFi Connect. Everything here was worked out by us and can change with
> any Connect update. Not affiliated with Ubiquiti. See [DISCLAIMER.md](DISCLAIMER.md).

This document is for anyone who wants to build on UniFi Connect: a Home Assistant integration, an MCP server for an AI
assistant, a script or a dashboard. It explains how we researched the API, lists every endpoint and data structure we
know, every screen action with its arguments, and the lessons we learned running sixteen Display Cast Pro screens in a
busy building. [docs/API.md](docs/API.md) is the short reference; this is the long story.

## 1. The research

**Why.** We run digital signage on Display Cast Pro screens: welcome slides, wayfinding, event programmes. Our marketing
team works in the Connect web app, but we also wanted to automate it and let an AI assistant help: switch screens for
an event, upload a slide, check which screens are offline. Ubiquiti offers no public API for Connect, and the API key of
the UniFi Network application does not open it. Community work existed for power, brightness and URL on Connect
displays, but nothing for playlists, layouts, media or automations.

**How.**

1. **The web app as the specification.** The Connect web app is a single-page app whose code is served from Ubiquiti's
   public CDN. We read the request builder in its JavaScript bundles (version 3.24.27): the resource names, the HTTP
   methods and the bodies it sends. That gave the map in section 4.
2. **Confirm every path on a real console.** Each path was tried with one `GET`, and each kind of change once on a test
   item (a test playlist, a test folder, one screen), before we relied on it.
3. **Read what the console says about itself.** Devices list the actions they support. Device groups list the same
   actions with a full JSON schema of the arguments (section 6). `configs/info` gives the version and limits.
4. **Run it for real.** From November 2026 we used it daily for events: dozens of playlists, hundreds of slides,
   scheduled switches. Most of the lessons in section 9 come from that.
5. **Learn from others.** The Home Assistant integrations of iamslan, danielsza and renssies showed the login, the
   action call and the firmware 1.6.4 change (see [CREDITS.md](CREDITS.md)).

**What we did not do.** No firmware was opened or changed, no protection was bypassed and no hidden service interfaces
were used. Everything here is what the Connect web app itself does for a logged-in user.

**Test set-up.** A UniFi OS console with Connect backend 3.24.28 and web app 3.24.27, sixteen Display Cast Pro screens
(portrait and landscape) on Ethernet and Wi-Fi, four device groups, about 330 playlists, 70 layouts and 250 media items.

## 2. Login and session

- `POST https://<console>/api/auth/login` with `{"username", "password", "token": "", "rememberMe": false}`.
  The answer sets a session cookie and gives a CSRF token in the header `X-Csrf-Token` (some versions:
  `X-Updated-Csrf-Token`).
- Every later call: cookie plus header `X-Csrf-Token`. When an answer carries `X-Updated-Csrf-Token`, use that from now on.
- On `401`: log in once more and repeat the call once. Log in again before the session gets old (we do so after 50 minutes).
- Use a **local UniFi OS account with rights on Connect only**. An API key for the Network application gives `401`
  on Connect.
- The console has a self-signed certificate. Cookies are set for the address you use, also for a bare IP address (in
  aiohttp: `CookieJar(unsafe=True)`).

## 3. Answers and errors

- Base path: `https://<console>/proxy/connect/api/v2/<resource>`.
- Lists: `{"err": null, "type": "collection", "data": [...], "offset": 0, "limit": n, "total": n}`.
- Single objects and results: `{"err": null, "type": "single", "data": {...}}` (an action answers `"data": "OK"`).
- Errors: HTTP 4xx with `{"error": {"err": {"msg": "...", "metadata": {...}}}}`, or a short `{"error": "..."}`. Known
  codes: `LAYERS_EXCEEDED` (folders too deep), `AUTOMATION_CONFLICT`, `MAX_FILE_SIZE_EXCEEDED`, `UNSUPPORTED_MEDIA_TYPE`,
  `NO_EXTERNAL_DISK`, `INVALID_MULTIPART_FILE`, `media not found`.
- A resource that does not exist on your version answers `404`.

## 4. Endpoints

**R** = read and confirmed; **W** = change confirmed on a test item; **S** = seen in the web app, not tested by us.

| Resource | Method and path | Body or query | Status |
|---|---|---|---|
| Console | `GET configs/info` | version (`connectBackend`, `connectFrontend`), `consoleName`, `timezone`, limits (`assets.maxSizeMB`, `apk.maxSizeMB`), feature switches. **Also secrets** (`devicePassword`, payment settings): keep only the keys you need and never log or show the rest | R |
| Devices | `GET devices?shadow=true` | every device, with its settings in `shadow` | R |
| | `PUT devices/{id}` | name and settings | S |
| | `PATCH devices/{id}/status` | `{id, name, args}`: run one action (section 6) | W |
| | `PATCH devices/status?group={groupId}` | the same for every screen of a group, with the **group's** action id | S |
| | `GET devices/foreign/{id}/snapshot` | for other UniFi devices; not for Connect screens | S |
| Groups | `GET groups` | groups with `supportedActions` and argument schemas | R |
| | `POST groups` | `{name, logo: null, classifications: ["Displays"], type: "LOCATION"}` | S |
| | `PUT groups/{id}` | `{name, logo, classifications}` | S |
| | `PUT groups/{id}/devices` | `{devices: [ids], zones: [], keypads: []}`. **Replaces** the whole member list: build it from every screen's `groups[]` first | W |
| | `DELETE groups/{id}` | | S |
| Folders | `GET folders` | with lists of the ids in each folder | R |
| | `POST folders` | `{name, parent}`; `parent` is required (use the root folder) | W |
| | `PATCH folders/{id}` | `{name}` | W |
| | `POST folders/{id}` | `{media: [], playlists: [], layouts: [], folders: []}`: move items into this folder | W |
| | `POST folders/delete` | `{folderIds: [id]}` | S |
| Media | `GET assets/media` | every image, video and audio file | R |
| | `POST assets` + `PATCH assets/upload/{id}` | upload with TUS 1.0 (section 7) | W |
| | `PATCH assets/{id}` | `{name}` | S |
| | `DELETE assets/{id}?service=media` | | S |
| | `GET download/thumbnails/{id}?service=media` | thumbnail (JPEG); the path is in `asset.thumbnails[].path` | R |
| | `GET download/{id}` | the original file; the path is in `asset.path` | R |
| Apps | `GET assets/apk` | Android apps uploaded for screens that run apps | R |
| Playlists | `GET playlists` | with `contents[]` holding each slide and its full asset | R |
| | `POST playlists` | `{folderId, name}`; `folderId` is required | W |
| | `PUT playlists/{id}` | `{name, bgm, contents: [{id: assetId, mute, duration, transition}]}` | W |
| | `PATCH playlists/{id}` | `{name}` | W |
| | `DELETE playlists/{id}` | | S |
| Layouts | `GET layouts` | design under `metadata.page` and `metadata.shapes` | R |
| | `POST layouts`, `PUT layouts/{id}` | multipart: part `data` with JSON `{page, folderId}`, optional part `file` with a PNG thumbnail | S |
| | `PATCH layouts/{id}` | `{page: {layout: name}}` | S |
| | `DELETE layouts/{id}` | | S |
| Fonts | `GET layouts/fonts`; `POST layouts/fonts` (multipart `file`); `DELETE layouts/fonts/{id}` | ttf, otf, woff, woff2 | R |
| Automations | `GET automation` | | R |
| | `POST automation?force=false` | the automation (section 8) | W |
| | `PUT automation/{id}?force=false` | the full automation | W |
| | `POST automation/{id}` | run it now | W |
| | `DELETE automation/{id}` | | W |
| Other | `GET favorite-resources`, `ap-zones`, `icons`, `accessToken`, `lutron`, `groups/evsLoadBalance` | answer `200`; for other Connect product lines and the web app | R |
| | `GET stats`, `system`, `firmware`, `controlPanels`, `daylight`, `users`, `analytics` | named in the web app; `404` on our version as plain `GET` | R |

## 5. Data model

Only the fields that matter for signage. Times are Unix seconds or milliseconds. Ids are UUIDs.

### Device (`GET devices?shadow=true`)

| Field | Meaning |
|---|---|
| `id`, `name`, `mac`, `ip`, `hostname`, `firmwareVersion` | identity |
| `online` (bool), `state` (`ADOPTED`), `lastBootTimestamp` | status |
| `type.fullName` (`Display Cast Pro`), `type.platform` (`UC-Cast-Pro`), `type.supportedActions[] {id, name}` | model and its actions (no argument schemas here) |
| `groups[] {id, name, type}` | groups the screen is in. **This is the only place membership shows**: `GET groups` does not list members |
| `featureFlags` | `mode.enum` (`digitalSignage`, `web`, `youtube`, `layout`), `volume {min, max}`, `hdmiResolutions.resolutions.enum`, `cecSupported`, `isSupport4k`, `scalingModeSupported` |
| `extraInfo` | `resolution`, `maxVolume`, `maxBrightness`, `connectionType`, `linkQuality`, `ethIP`, `wifiIP` |
| `shadow` | the current settings, below |

`shadow`: `display` (screen on), `mode` (`digitalSignage`, `web`, `youtube`, ...), `subMode` (`playlist` or `layout`),
`playlistId`, `layoutId`, `playlistDigest`, `layoutDigest` (change when the content changes), `rotate`
(`portraitPrim`, `portraitSec`, `landscapePrim`, `landscapeSec`), `signageScreenFit` (`fit`, `fill`), `volume`,
`brightness`, `hdmiRes`, `autoReload`, `autoRotate`, `cecAutoOn`, `cecAutoOff`, `isSupportCec`, `sleepMode`,
`memorizePlaylist`, `currentHomePage`, `currentYouTubePage`, `locating`, `appList`.

### Group (`GET groups`)

`id`, `name`, `type` (`LOCATION`), `classifications` (`Displays`), `parent`, `children`, `logo`, and `supportedActions[]`
with `{id, name, category, args}`, where `args` is a **JSON schema** of the arguments (section 6).

### Folder (`GET folders`)

`id`, `name`, `type` (`ROOT` for the top folder, named `/`), `parent`, and the ids of what it holds: `media[]`,
`playlists[]`, `layouts[]`. Folders have a maximum depth (`LAYERS_EXCEEDED`).

### Media (`GET assets/media`)

`id`, `name`, `folder`, `mime`, `type.name` (`JPEG`, `PNG`, `MP4`, `UNKNOWN`), `size`, `digest`, `metadata {width, height,
duration}`, `hasAudio`, `state` (`READY` or `FAILED`), `isAvailable`, `path` (download), `m3u8Path` (video stream),
`thumbnails[] {id, path, mime, pixelSize, screenFit, size}`, and `playlists[]`: the playlists that use it.

Thumbnails: one plain thumbnail without `pixelSize` keeps the asset's own shape; the others are rendered for a
screen shape and fit (for example `800x1280` with `screenFit: fill`). To show what a screen displays, pick the one that
matches the screen's `rotate` and `signageScreenFit`, and fall back to the plain one.

### Playlist (`GET playlists`)

`id`, `name`, `folder`, `type`, `digest`, `bgm` (background music or `null`), and `contents[]` with `{id, duration,
mute, transition, asset: {the full media object}}`. `type` is `PLAYLIST` for a real playlist, or `MEDIA` for the
playlist Connect makes when someone puts an image or video straight on a screen. Its `name` is its own `id`.

### Layout (`GET layouts`)

`id`, `folder`, `digest`, `isAvailable`, and `metadata`:
- `page`: `id`, `layout` (the name), `size [w, h]`, `camera {point, zoom}`, `metadata.fonts[]`;
- `shapes[]`: the elements on the canvas, each with `id`, `type`, `name`, `point`, `size`, `rotation`, `childIndex`,
  `parentId`, `assetId[]`, `url`, `isHidden`, `isLocked`, `isMute`, `isAssetFit`, `lexical` (rich text);
- `ver`.

Element types in the web app: `image`, `video`, `playlist`, `unsplash`, `rect`, `audio`, `overlay`, `text`, `datetime`
(clock), `ticker`. `GET layouts` gives no thumbnail.

### Automation (`GET automation`)

See section 8. Fonts: `{id, name, digest, createdAt, updatedAt}`.

## 6. Screen actions

Run an action on one screen with `PATCH devices/{id}/status` and the body
`{"id": "<action id>", "name": "<action name>", "args": {...}}` (leave `args` out when there are none).

**Where the ids come from.** Each screen lists its actions in `type.supportedActions` (`{id, name}`). Each group lists
the same actions in its own `supportedActions`, but **with different ids** and **with the JSON schema of the
arguments**. Use the screen's id for one screen and the group's id for the whole group. Never hard-code ids: they
differ per model and can change with firmware. The argument keys changed at screen firmware 1.6.4, so read the
schema from a group instead of guessing.

The actions of a Display Cast Pro, with the schemas the groups report (Connect 3.24):

| Action | Arguments | Notes |
|---|---|---|
| `display_on`, `display_off` | none | screen (HDMI output) on or off; **verified** |
| `play` | `{"playlistId": string}` | show a playlist now; **verified** |
| `play_layout` | `{"layoutId": string}` | show a layout now; **verified** |
| `stop` | none | stop playback |
| `switch` | `{"mode": "digitalSignage" \| "web" \| "youtube"}` | change mode |
| `volume` | `{"value": number 0–40}` | **verified** |
| `rotate` | `{"scale": "portraitPrim" \| "portraitSec" \| "landscapePrim" \| "landscapeSec"}` | orientation; *Sec* is upside down |
| `signage_screen_fit` | `{"value": "fit" \| "fill"}` | how media fill the screen |
| `set_hdmi_resolution` | `{"resolution": "1080p60" \| "2160p30" \| "auto"}` | values per model in `featureFlags` |
| `cec_auto_on`, `cec_auto_off` | `{"enable": boolean}` | turn the TV on or off over HDMI-CEC together with the screen |
| `load_website`, `load_youtube` | `{"url": string}` | web or YouTube mode |
| `refresh_website` | none | reload the page |
| `enable_auto_reload`, `disable_auto_reload` | none | reload the web page by itself |
| `start_locating`, `stop_locating` | none | blink the screen so you can find it; **verified** |
| `reboot` | none | restart the Display Cast; **verified** |
| `fw update` | none | firmware update (only on the device; not in groups) |

The answer is `{"type": "single", "data": "OK"}`. The new state shows in `shadow` a few seconds later. A screen that is
offline does not get the action: nothing is queued.

## 7. Uploading media (TUS 1.0)

The web app uploads with the TUS resumable upload protocol:

1. `POST assets` with an empty body and the headers `Tus-Resumable: 1.0.0`, `Upload-Length: <bytes>` and
   `Upload-Metadata`: comma-separated `key base64(value)` pairs for `filename`, `digest` (MD5 in hex), `mime`,
   `service` (`media`), `deviceIds` (comma-separated, may be empty) and `folderId` (may be empty).
2. Connect answers with a `Location` header: `.../api/v2/assets/upload/<id>`.
3. Send the file in chunks with `PATCH` to that path, with `Tus-Resumable`, `Upload-Offset` and
   `Content-Type: application/offset+octet-stream`. The answer gives the new `Upload-Offset`. The web app uses chunks
   of 0.5 to 5 MB.
4. Connect then converts the file. Read `assets/media` until its `state` is `READY`. **`FAILED` happens**: such an item
   never plays, even when it is in a playlist. Large or unusual videos fail more often; re-encode to 1080p H.264 first.

Allowed: jpg, png, gif, bmp, mp4, mp3, m4a, wav. Size limits are in `configs/info`.

## 8. Automations

An automation sets screens to a state at a time:

```json
{
  "name": "Event: opening",
  "icon": "default",
  "enabled": true,
  "events": {"schedules": [{"hour": 8, "minute": 0, "dayOfWeek": "0,1,2,3,4,5,6",
                             "repeatFor": 1, "notBefore": "2026-11-18 00:00:00", "notAfter": "2026-11-18 23:59:59"}]},
  "actions": {"devices": [{"device": "<device id>", "options": {}, "relayShadow": {},
                           "shadow": {"display": true, "mode": "digitalSignage", "subMode": "playlist",
                                      "playlistId": "<playlist id>", "rotate": "portraitSec",
                                      "signageScreenFit": "fit", "volume": 30}}],
              "zones": [], "keypads": []}
}
```

- `POST automation/{id}` runs it at once, which is the most reliable way to set many screens in one go.
- A clash with another automation answers `AUTOMATION_CONFLICT`; `?force=true` saves it anyway.
- `notBefore` and `notAfter` limit the dates. Connect stores them as `YYYY-MM-DD HH:MM:SS` (it also accepts a bare
  date). `repeatFor` is `1` on the one-off events we have seen.
- One-off events have no `dayOfWeek`; recurring ones list days as numbers, e.g. `"0,1,2,3,4,5,6"`. **Which number is
  Sunday is not verified**: every automation we have seen uses all seven days. This repository assumes cron style
  (0 = Sunday).
- An automation with `schedules: []` only runs by hand (`POST automation/{id}`).
- Times are in the console's time zone (`timezone` in `configs/info`).

## 9. What we learned

1. **Leave `display` out of a shadow and Connect drops the whole shadow.** Always send `display` plus `playlistId`
   (or `layoutId`) in every device of an automation.
2. **Offline screens miss everything.** A scheduled automation or an action for a screen that is offline at that moment
   is not queued. The screen keeps its old content when it comes back. Check `online` after each switch and run the
   automation again (`POST automation/{id}`) for screens that missed it.
3. **New playlists and folders need a folder id.** Use the folder with `type: "ROOT"`.
4. **Media can fail to process** (`state: FAILED`). Check after every upload.
5. **Group actions have their own ids.** Sending a screen's action id to the group endpoint does not work.
6. **Argument keys changed at screen firmware 1.6.4.** Read them from the group schema.
7. **Names are not unique and change.** Different playlists can share a name, and someone can rename one at any time.
   Keep the id; show the name. A list of names that you cached once goes stale (we saw a Home Assistant select stuck on
   "unknown" because its options were old names while the screens reported new ones).
8. **`MEDIA` playlists appear by themselves** when someone drags an image onto a screen in the app. Their `name` is
   their own `id`, so "has a name" is not enough: treat `name == id` as unnamed and label them by their first asset.
   On our console 244 of 333 playlists were like this.
9. **Lists get long.** A busy console has hundreds of playlists. Cache them and read them again only every few minutes,
   or when a screen shows an id you do not know yet.
10. **There is no screenshot.** What you can show is the assigned playlist or layout and its first thumbnail, not what
    the screen really displays at this second.
11. **A temporary automation is a good bulk tool:** create it, run it, check `shadow`, delete it.
12. **The Network application is a different API.** Its key does not work here, and a full admin account is more than
    you need.
13. **Network problems look like Connect problems.** A Wi-Fi screen that drops off (interference, a rogue DHCP server
    on the same network) misses switches; Connect cannot reach it. Check the network before the playlists.

## 10. Building your own MCP server or integration

What we would advise, from building the MCP server and the Home Assistant integration in this repository:

- **Reading is free; changing is two steps.** Return a preview first, with a one-time token bound to exactly those
  arguments, and only carry out the change when the same call comes back with the token after a person said yes. An AI
  assistant should never change what people see on screens without that yes.
- **Never retry a change automatically.** After a `5xx` or a time-out the outcome is unknown: read the state first.
- **Resolve action ids at run time** from the device (one screen) or the group (whole group), by name. Validate
  arguments against the group's schema before you send them.
- **Refuse automations without `display`** in a shadow, and warn that offline screens will miss them.
- **Log every change** (who, when, what, outcome) somewhere the people who run the screens can read.
- **Use a Connect-only local account,** stored as a secret, never in code or a repository.
- **Keep the MCP server local.** Use stdio, or HTTP bound to `127.0.0.1` with a bearer token, behind your own
  authentication if you expose it.
- **Cache playlists and layouts,** and re-read them when a screen shows an unknown id.
- **Give the assistant the overview in one call** (screens with online state and current content name, plus the lists
  of groups, folders, playlists, layouts and automations), so it does not need many calls to answer "what is on the
  screens now?".
- **Uploads:** take a URL (https) or base64, not a local path, and check `state` afterwards.
- **Test after every Connect update:** one read of each list, and one action on one screen.

The MCP server in [`mcp-server/`](mcp-server/) does all of this; its tools are a good starting list.

## 11. Open questions

Things we have not tested yet. Reports are welcome as an issue.

- Writing layouts (`POST`/`PUT layouts`): the exact multipart body and whether a thumbnail is required.
- `PUT devices/{id}` for settings other than the name.
- Other Connect screens (Connect Display, Display Cast without Pro) and EV stations: their actions and schemas.
- Live events or a websocket for changes; we poll.
