"""OAuth config flow for Hue Remote; after login it creates an application key on the bridge."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN, ROUTE


class OAuth2FlowHandler(config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN):
    DOMAIN = DOMAIN

    @property
    def logger(self) -> logging.Logger:
        return logging.getLogger(__name__)

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        session = async_get_clientsession(self.hass)
        auth = {"Authorization": f"Bearer {data['token']['access_token']}"}
        # Remote "press" of the link button, then register an application key.
        await session.put(f"{ROUTE}/api/0/config", json={"linkbutton": True}, headers=auth)
        resp = await session.post(f"{ROUTE}/api", json={"devicetype": "hjem#homeassistant"}, headers=auth)
        result = await resp.json(content_type=None)
        try:
            app_key = result[0]["success"]["username"]
        except (KeyError, IndexError, TypeError):
            self.logger.error("Hue app key registration failed: %s", result)
            return self.async_abort(reason="app_key_failed")
        cfg = await session.get(f"{ROUTE}/clip/v2/resource/bridge", headers={**auth, "hue-application-key": app_key})
        bridges = (await cfg.json(content_type=None)).get("data", [])
        await self.async_set_unique_id(bridges[0]["bridge_id"] if bridges else app_key)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Philips Hue", data={**data, "app_key": app_key})
