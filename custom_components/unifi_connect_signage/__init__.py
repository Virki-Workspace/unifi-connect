"""UniFi Connect Signage (unofficial) for Home Assistant.

Not affiliated with or endorsed by Ubiquiti Inc. UniFi and UniFi Connect are trademarks of
Ubiquiti Inc. The Connect API is undocumented and can change with any Connect update.
"""

from __future__ import annotations

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from datetime import date, timedelta

from homeassistant.util import dt as dt_util

from .client import ConnectClient, ConnectError, automation_runs, event_automation, members_of
from .const import CONF_SCAN_INTERVAL, CONF_VERIFY_SSL, DEFAULT_SCAN_INTERVAL, DOMAIN, PLATFORMS
from .coordinator import ConnectCoordinator, describe_shadow, layout_name, playlist_label
from .editing import register_edit_services
from .views import AssetView, Signer

type ConnectConfigEntry = ConfigEntry[ConnectCoordinator]

SERVICE_DEVICE_ACTION = "device_action"
SERVICE_RUN_AUTOMATION = "run_automation"
SERVICE_ADD_TO_GROUP = "add_to_group"
SERVICE_REMOVE_FROM_GROUP = "remove_from_group"
SERVICE_CREATE_GROUP = "create_group"
SERVICE_GROUP_ACTION = "group_action"
SERVICE_SCHEDULE_CONTENT = "schedule_content"
SERVICE_GET_SCHEDULE = "get_schedule"
SERVICE_GET_OVERVIEW = "get_overview"

DEVICE_ACTION_SCHEMA = vol.Schema({
    vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Required("action"): cv.string,
    vol.Optional("args", default={}): dict,
})
RUN_AUTOMATION_SCHEMA = vol.Schema({vol.Required("automation"): cv.string})
GROUP_MEMBER_SCHEMA = vol.Schema({
    vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Required("group"): cv.string,
})
CREATE_GROUP_SCHEMA = vol.Schema({
    vol.Required("name"): cv.string,
    vol.Optional("device_id", default=[]): vol.All(cv.ensure_list, [cv.string]),
})
GROUP_ACTION_SCHEMA = vol.Schema({
    vol.Required("group"): cv.string,
    vol.Required("action"): cv.string,
    vol.Optional("args", default={}): dict,
})
SCHEDULE_CONTENT_SCHEMA = vol.Schema({
    vol.Required("name"): cv.string,
    vol.Required("content"): cv.string,
    vol.Required("start_date"): cv.date,
    vol.Optional("end_date"): cv.date,
    vol.Required("time"): cv.time,
    vol.Optional("device_id", default=[]): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("group"): cv.string,
    vol.Optional("back_to"): cv.string,
})
GET_SCHEDULE_SCHEMA = vol.Schema({
    vol.Optional("days", default=7): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
    vol.Optional("device_id", default=[]): vol.All(cv.ensure_list, [cv.string]),
})


async def async_setup_entry(hass: HomeAssistant, entry: ConnectConfigEntry) -> bool:
    session = async_create_clientsession(
        hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False), cookie_jar=aiohttp.CookieJar(unsafe=True))
    client = ConnectClient(entry.data[CONF_HOST], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                           session=session, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False))
    coordinator = ConnectCoordinator(hass, entry, client, entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    await coordinator.async_config_entry_first_refresh()
    coordinator.signer = Signer(hass, entry.entry_id)
    entry.runtime_data = coordinator
    if getattr(hass, "http", None) is not None and not hass.data.get(f"{DOMAIN}_view"):
        hass.http.register_view(AssetView(hass))  # opens slides (images, clips) from the slide list
        hass.data[f"{DOMAIN}_view"] = True
    await _register_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    _register_services(hass)
    return True


CARD_URL = f"/{DOMAIN}/unifi-connect-editor-card.js"


async def _register_card(hass: HomeAssistant) -> None:
    """Serve the editor card and load it in every dashboard, so no manual resource step is needed."""
    if hass.data.get(f"{DOMAIN}_card") or getattr(hass, "http", None) is None:
        return
    from pathlib import Path

    from homeassistant.components.http import StaticPathConfig
    from homeassistant.loader import async_get_integration

    path = Path(__file__).parent / "frontend" / "unifi-connect-editor-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), True)])
    hass.data[f"{DOMAIN}_card"] = True
    try:
        from homeassistant.components.frontend import add_extra_js_url

        version = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    except (ImportError, KeyError):  # no frontend loaded (tests, minimal setups): add the card as a resource by hand
        pass


async def _reload(hass: HomeAssistant, entry: ConnectConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConnectConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def _coordinators(hass: HomeAssistant) -> list[ConnectCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]


def _screens_of(hass: HomeAssistant, ha_ids: list[str]) -> tuple[ConnectCoordinator, list[str]]:
    """Home Assistant device ids -> (coordinator, Connect device ids). All must be on one console."""
    reg = dr.async_get(hass)
    coord, out = None, []
    for ha_id in ha_ids:
        dev = reg.async_get(ha_id)
        connect_id = next((i for d, i in (dev.identifiers if dev else []) if d == DOMAIN), None)
        c = next((x for x in _coordinators(hass) if connect_id in x.data.devices), None)
        if not c:
            raise HomeAssistantError(f"{ha_id} is not a UniFi Connect screen")
        if coord and c is not coord:
            raise HomeAssistantError("all screens must be on the same console")
        coord = c
        out.append(connect_id)
    if not coord:
        raise HomeAssistantError("no screens given")
    return coord, out


def _group(coord: ConnectCoordinator, want: str) -> dict:
    """A group by id or by name (case does not matter)."""
    for g in coord.data.groups:
        if want in (g.get("id"), g.get("name")) or (g.get("name") or "").casefold() == want.casefold():
            return g
    names = ", ".join(sorted(g.get("name") or "" for g in coord.data.groups))
    raise HomeAssistantError(f"no Connect group '{want}'. Groups: {names}")


def _content(coord: ConnectCoordinator, want: str) -> tuple[str, str]:
    """A playlist or layout by id or by the name shown in the Content select ('Layout: <name>' for layouts)."""
    data = coord.data
    w = want.strip()
    lw = w[len("Layout: "):] if w.startswith("Layout: ") else w
    for lid, lay in data.layouts.items():
        if lw in (lid, layout_name(lay)):
            return "layout", lid
    for pid, pl in data.playlists.items():
        if w in (pid, pl.get("name"), playlist_label(pl)):
            return "playlist", pid
    raise HomeAssistantError(f"no playlist or layout '{want}'")


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_DEVICE_ACTION):
        return

    async def device_action(call: ServiceCall) -> ServiceResponse:
        """Any action a screen supports, with raw arguments, e.g. rotate or signage_screen_fit."""
        reg = dr.async_get(hass)
        done = []
        for ha_id in call.data["device_id"]:
            dev = reg.async_get(ha_id)
            connect_id = next((i for d, i in (dev.identifiers if dev else []) if d == DOMAIN), None)
            coord = next((c for c in _coordinators(hass) if connect_id in c.data.devices), None)
            if not coord:
                raise HomeAssistantError(f"{ha_id} is not a UniFi Connect screen")
            try:
                await coord.client.device_action(coord.data.devices[connect_id], call.data["action"], call.data["args"])
            except ConnectError as err:
                raise HomeAssistantError(str(err)) from err
            done.append(connect_id)
            await coord.async_request_refresh()
        return {"done": done}

    async def run_automation(call: ServiceCall) -> ServiceResponse:
        """Start a Connect automation now, by id or by exact name. Offline screens miss it."""
        want = call.data["automation"]
        for coord in _coordinators(hass):
            hit = next((i for i, a in coord.data.automations.items() if want in (i, a.get("name"))), None)
            if hit:
                try:
                    await coord.client.run_automation(hit)
                except ConnectError as err:
                    raise HomeAssistantError(str(err)) from err
                await coord.async_request_refresh()
                return {"started": hit}
        raise HomeAssistantError(f"no Connect automation with id or name '{want}'")

    async def change_group(call: ServiceCall, add: bool) -> ServiceResponse:
        coord, ids = _screens_of(hass, call.data["device_id"])
        group = _group(coord, call.data["group"])
        current = members_of(coord.data.devices, group["id"])  # Connect replaces the list: start from all members
        new = list(dict.fromkeys(current + ids)) if add else [i for i in current if i not in ids]
        if new == current:
            return {"group": group.get("name"), "screens": len(new), "changed": False}
        try:
            await coord.client.set_group_devices(group["id"], new)
        except ConnectError as err:
            raise HomeAssistantError(str(err)) from err
        coord.refresh_content_soon()
        await coord.async_request_refresh()
        return {"group": group.get("name"), "screens": len(new), "changed": True}

    async def add_to_group(call: ServiceCall) -> ServiceResponse:
        """Put screens in a Connect group (the other screens in the group stay)."""
        return await change_group(call, True)

    async def remove_from_group(call: ServiceCall) -> ServiceResponse:
        """Take screens out of a Connect group (the other screens in the group stay)."""
        return await change_group(call, False)

    async def create_group(call: ServiceCall) -> ServiceResponse:
        coords = _coordinators(hass)
        coord, ids = _screens_of(hass, call.data["device_id"]) if call.data["device_id"] else (coords[0] if coords else None, [])
        if not coord:
            raise HomeAssistantError("no UniFi Connect console is set up")
        if any((g.get("name") or "").casefold() == call.data["name"].casefold() for g in coord.data.groups):
            raise HomeAssistantError(f"a group named '{call.data['name']}' exists already")
        try:
            made = await coord.client.create_group(call.data["name"])
            gid = ((made or {}).get("data") or {}).get("id") if isinstance(made, dict) else None
            if not gid:  # the answer did not carry the id: look the new group up by name
                gid = next((g.get("id") for g in await coord.client.groups()
                            if (g.get("name") or "").casefold() == call.data["name"].casefold()), None)
            if not gid:
                raise HomeAssistantError("the group was made, but Connect did not say its id; add screens with add_to_group")
            if ids:
                await coord.client.set_group_devices(gid, ids)
        except ConnectError as err:
            raise HomeAssistantError(str(err)) from err
        coord.refresh_content_soon()
        await coord.async_request_refresh()
        return {"group": call.data["name"], "id": gid, "screens": len(ids)}

    async def group_action(call: ServiceCall) -> ServiceResponse:
        """One action on every screen of a group, e.g. play, display_off, volume."""
        for coord in _coordinators(hass):
            try:
                group = _group(coord, call.data["group"])
            except HomeAssistantError:
                continue
            try:
                await coord.client.group_action(group, call.data["action"], call.data["args"])
            except ConnectError as err:
                raise HomeAssistantError(str(err)) from err
            await coord.async_request_refresh()
            return {"group": group.get("name"), "screens": len(members_of(coord.data.devices, group["id"]))}
        raise HomeAssistantError(f"no Connect group '{call.data['group']}'")

    async def schedule_content(call: ServiceCall) -> ServiceResponse:
        """Make a Connect automation: show a playlist or layout on screens at a time, every day from start to end date."""
        if call.data["device_id"]:
            coord, ids = _screens_of(hass, call.data["device_id"])
        else:
            coords = _coordinators(hass)
            coord, ids = (coords[0] if coords else None), []
        if not coord:
            raise HomeAssistantError("no UniFi Connect console is set up")
        if call.data.get("group"):
            ids += members_of(coord.data.devices, _group(coord, call.data["group"])["id"])
        if not ids:
            raise HomeAssistantError("give screens or a group with screens")
        kind, cid = _content(coord, call.data["content"])
        first: date = call.data["start_date"]
        last: date = call.data.get("end_date") or first
        at = call.data["time"]
        made = []
        try:
            plan = [event_automation(f"Event: {call.data['name']}", ids, first, last, at.hour, at.minute,
                                     **({"playlist_id": cid} if kind == "playlist" else {"layout_id": cid}))]
            if call.data.get("back_to"):
                bkind, bid = _content(coord, call.data["back_to"])
                nxt = last + timedelta(days=1)
                plan.append(event_automation(f"Event: {call.data['name']} (back)", ids, nxt, nxt, at.hour, at.minute,
                                             **({"playlist_id": bid} if bkind == "playlist" else {"layout_id": bid})))
            for a in plan:
                await coord.client.create_automation(a)
                made.append(a["name"])
        except ConnectError as err:
            raise HomeAssistantError(f"{err} (made so far: {', '.join(made) or 'none'})") from err
        coord.refresh_content_soon()
        await coord.async_request_refresh()
        return {"made": made, "screens": len(ids),
                "note": "Screens that are offline at that time miss the switch; check them afterwards."}

    async def get_schedule(call: ServiceCall) -> ServiceResponse:
        """Read only: the coming switches per screen, in plain words (for dashboards, scripts and AI assistants)."""
        now = dt_util.utcnow()
        only = set(_screens_of(hass, call.data["device_id"])[1]) if call.data["device_id"] else None
        out = []
        for coord in _coordinators(hass):
            data = coord.data
            for run in automation_runs(data.automations, now, now + timedelta(days=call.data["days"]), coord.console_tz):
                screens = [{"screen": (data.devices.get(x["device"]) or {}).get("name") or x["device"],
                            "switches_to": describe_shadow(data, x["shadow"])}
                           for x in run["devices"] if only is None or x["device"] in only]
                if screens:
                    out.append({"at": run["at"].isoformat(), "automation": run["name"], "screens": screens})
            if only is None:
                manual = sorted(a.get("name") or a.get("id") for a in data.automations.values()
                                if not ((a.get("events") or {}).get("schedules")))
                out.append({"manual_automations": manual})
        return {"switches": out}

    async def get_overview(call: ServiceCall) -> ServiceResponse:
        """Read only: every screen with online state, what it shows, its groups and its next switch."""
        now = dt_util.utcnow()
        out, groups = [], []
        for coord in _coordinators(hass):
            data = coord.data
            runs = automation_runs(data.automations, now, now + timedelta(days=14), coord.console_tz)
            for did, d in data.devices.items():
                sh = d.get("shadow") or {}
                if "display" not in sh:
                    continue
                nxt = next(({"at": r["at"].isoformat(), "automation": r["name"],
                             "switches_to": describe_shadow(data, x["shadow"])}
                            for r in runs for x in r["devices"] if x["device"] == did), None)
                out.append({"screen": d.get("name"), "online": bool(d.get("online")), "display_on": sh.get("display"),
                            "mode": sh.get("mode"), "shows": describe_shadow(data, sh),
                            "groups": [g.get("name") for g in d.get("groups") or [] if isinstance(g, dict)],
                            "next_switch": nxt})
            groups += [{"group": g.get("name"), "screens": [data.devices[i].get("name") for i in members_of(data.devices, g["id"])]}
                       for g in data.groups if g.get("id")]
        return {"screens": out, "groups": groups}

    hass.services.async_register(DOMAIN, SERVICE_ADD_TO_GROUP, add_to_group, schema=GROUP_MEMBER_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_REMOVE_FROM_GROUP, remove_from_group, schema=GROUP_MEMBER_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_CREATE_GROUP, create_group, schema=CREATE_GROUP_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_GROUP_ACTION, group_action, schema=GROUP_ACTION_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_SCHEDULE_CONTENT, schedule_content, schema=SCHEDULE_CONTENT_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_GET_SCHEDULE, get_schedule, schema=GET_SCHEDULE_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, SERVICE_GET_OVERVIEW, get_overview, schema=vol.Schema({}),
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, SERVICE_DEVICE_ACTION, device_action, schema=DEVICE_ACTION_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_RUN_AUTOMATION, run_automation, schema=RUN_AUTOMATION_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    register_edit_services(hass)
