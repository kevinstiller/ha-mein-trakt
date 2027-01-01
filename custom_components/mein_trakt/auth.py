"""Anmeldung bei Trakt (OAuth mit PKCE, ohne Client Secret)."""

from collections.abc import Callable, Mapping
from typing import Any

from aiohttp import ClientResponse, ClientTimeout

from homeassistant.core import HomeAssistant
from homeassistant.helpers.config_entry_oauth2_flow import (
    LocalOAuth2ImplementationWithPkce,
)

from .api import TraktApi
from .const import AUTHORIZE_URL, DOMAIN, TOKEN_URL


def implementation(
    hass: HomeAssistant, client_id: str
) -> LocalOAuth2ImplementationWithPkce:
    """Anmeldeweg für die eigene Trakt-App."""
    return LocalOAuth2ImplementationWithPkce(
        hass, DOMAIN, client_id, AUTHORIZE_URL, TOKEN_URL
    )


def create_api(request: Callable[..., Any], client_id: str) -> TraktApi:
    """Schnittstelle über eine angemeldete Anfragefunktion von Home Assistant."""

    async def fetch(
        url: str, params: dict[str, str], headers: dict[str, str]
    ) -> tuple[int, Mapping[str, str], Any]:
        response: ClientResponse = await request(
            "GET", url, params=params, headers=headers, timeout=ClientTimeout(total=30)
        )
        async with response:
            body = await response.json() if response.status == 200 else None
            return response.status, response.headers, body

    return TraktApi(fetch, client_id)
