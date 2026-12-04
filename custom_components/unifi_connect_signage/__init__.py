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

from .client import ConnectClient, ConnectError
from .const import CONF_SCAN_INTERVAL, CONF_VERIFY_SSL, DEFAULT_SCAN_INTERVAL, DOMAIN, PLATFORMS
from .coordinator import ConnectCoordinator

type ConnectConfigEntry = ConfigEntry[ConnectCoordinator]

SERVICE_DEVICE_ACTION = "device_action"
SERVICE_RUN_AUTOMATION = "run_automation"

DEVICE_ACTION_SCHEMA = vol.Schema({
    vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Required("action"): cv.string,
    vol.Optional("args", default={}): dict,
})
RUN_AUTOMATION_SCHEMA = vol.Schema({vol.Required("automation"): cv.string})


async def async_setup_entry(hass: HomeAssistant, entry: ConnectConfigEntry) -> bool:
    session = async_create_clientsession(
        hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False), cookie_jar=aiohttp.CookieJar(unsafe=True))
    client = ConnectClient(entry.data[CONF_HOST], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                           session=session, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False))
    coordinator = ConnectCoordinator(hass, entry, client, entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    _register_services(hass)
    return True


async def _reload(hass: HomeAssistant, entry: ConnectConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConnectConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def _coordinators(hass: HomeAssistant) -> list[ConnectCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]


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

    hass.services.async_register(DOMAIN, SERVICE_DEVICE_ACTION, device_action, schema=DEVICE_ACTION_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_RUN_AUTOMATION, run_automation, schema=RUN_AUTOMATION_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
