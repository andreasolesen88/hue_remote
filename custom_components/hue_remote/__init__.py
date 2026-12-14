"""Hue Remote: control a Philips Hue bridge through the official Hue Remote API (cloud)."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

DOMAIN = "hue_remote"
OAUTH2_AUTHORIZE = "https://api.meethue.com/v2/oauth2/authorize"
OAUTH2_TOKEN = "https://api.meethue.com/v2/oauth2/token"
ROUTE = "https://api.meethue.com/route"
PLATFORMS = [Platform.LIGHT, Platform.SCENE, Platform.BINARY_SENSOR, Platform.SENSOR]
_LOGGER = logging.getLogger(__name__)


class HueRemoteApi:
    """Calls the bridge's CLIP v2 API through api.meethue.com/route."""

    def __init__(self, hass: HomeAssistant, oauth, app_key: str) -> None:
        self.oauth = oauth
        self.app_key = app_key
        self.session = async_get_clientsession(hass)

    async def request(self, method: str, path: str, json: Any | None = None) -> Any:
        await self.oauth.async_ensure_token_valid()
        resp = await self.session.request(
            method,
            f"{ROUTE}/clip/v2{path}",
            json=json,
            headers={
                "Authorization": f"Bearer {self.oauth.token['access_token']}",
                "hue-application-key": self.app_key,
            },
        )
        if resp.status in (401, 403):
            raise ConfigEntryAuthFailed(f"Hue rejected the request ({resp.status})")
        if resp.status >= 400:
            raise HomeAssistantError(f"Hue {method} {path} -> {resp.status}: {(await resp.text())[:200]}")
        return await resp.json(content_type=None)

    async def put(self, rtype: str, rid: str, body: dict) -> None:
        await self.request("PUT", f"/resource/{rtype}/{rid}", body)


class HueCoordinator(DataUpdateCoordinator[dict[str, dict[str, dict]]]):
    """Fetch every resource in one call: {type: {id: resource}}."""

    def __init__(self, hass: HomeAssistant, api: HueRemoteApi) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(seconds=15))
        self.api = api

    async def _async_update_data(self) -> dict[str, dict[str, dict]]:
        try:
            res = await self.api.request("GET", "/resource")
        except ConfigEntryAuthFailed:
            raise
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(str(err)) from err
        out: dict[str, dict[str, dict]] = {}
        for item in res.get("data", []):
            out.setdefault(item["type"], {})[item["id"]] = item
        return out


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    impl = await config_entry_oauth2_flow.async_get_config_entry_implementation(hass, entry)
    oauth = config_entry_oauth2_flow.OAuth2Session(hass, entry, impl)
    coordinator = HueCoordinator(hass, HueRemoteApi(hass, oauth, entry.data["app_key"]))
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return ok
