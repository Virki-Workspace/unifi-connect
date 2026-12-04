"""Set up with the console address and a local UniFi OS account that has rights on Connect only."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .client import ConnectAuthError, ConnectClient, ConnectError
from .const import CONF_HIDE_UNNAMED, CONF_SCAN_INTERVAL, CONF_VERIFY_SSL, DEFAULT_SCAN_INTERVAL, DOMAIN, MIN_SCAN_INTERVAL


async def _check(hass, data: dict[str, Any]) -> dict:
    session = async_create_clientsession(hass, verify_ssl=data.get(CONF_VERIFY_SSL, False),
                                         cookie_jar=aiohttp.CookieJar(unsafe=True))
    client = ConnectClient(data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], session=session,
                           verify_ssl=data.get(CONF_VERIFY_SSL, False))
    info = await client.info()
    await client.devices()
    return info


class ConnectConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await _check(self.hass, user_input)
            except ConnectAuthError:
                errors["base"] = "invalid_auth"
            except ConnectError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(user_input[CONF_HOST].strip().lower())
                self._abort_if_unique_id_configured()
                title = info.get("consoleName") or user_input[CONF_HOST]
                return self.async_create_entry(title=f"Connect {title}", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_USERNAME): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Optional(CONF_VERIFY_SSL, default=False): bool,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, **user_input}
            try:
                await _check(self.hass, data)
            except ConnectAuthError:
                errors["base"] = "invalid_auth"
            except ConnectError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        schema = vol.Schema({vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
                             vol.Required(CONF_PASSWORD): str})
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> "ConnectOptionsFlow":
        return ConnectOptionsFlow()


class ConnectOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
                vol.All(int, vol.Range(min=MIN_SCAN_INTERVAL, max=3600)),
            vol.Required(CONF_HIDE_UNNAMED, default=opts.get(CONF_HIDE_UNNAMED, True)): bool,
        })
        return self.async_show_form(step_id="init", data_schema=schema)
