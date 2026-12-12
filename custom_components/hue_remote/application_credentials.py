"""Application credentials for Hue Remote (client id/secret sent as HTTP Basic auth)."""
from __future__ import annotations

import base64

from homeassistant.components.application_credentials import (
    AuthImplementation,
    AuthorizationServer,
    ClientCredential,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import OAUTH2_AUTHORIZE, OAUTH2_TOKEN


class HueAuthImplementation(AuthImplementation):
    async def _token_request(self, data: dict) -> dict:
        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        resp = await async_get_clientsession(self.hass).post(
            self.token_url, data=data, headers={"Authorization": f"Basic {basic}"}
        )
        resp.raise_for_status()
        return await resp.json()


async def async_get_auth_implementation(hass: HomeAssistant, auth_domain: str, credential: ClientCredential):
    return HueAuthImplementation(
        hass, auth_domain, credential,
        AuthorizationServer(authorize_url=OAUTH2_AUTHORIZE, token_url=OAUTH2_TOKEN),
    )
