"""Einrichtung über die Oberfläche."""

from collections.abc import Mapping
import logging
from typing import Any

from aiohttp import ClientError
import probatio as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.config_entry_oauth2_flow import (
    MY_AUTH_CALLBACK_PATH,
    AbstractOAuth2FlowHandler,
    async_oauth2_request,
)

from .api import TraktError
from .auth import create_api, implementation
from .const import (
    CONF_CLIENT_ID,
    CONF_DAYS,
    CONF_MAX_ITEMS,
    DEFAULT_DAYS,
    DEFAULT_MAX_ITEMS,
    DOMAIN,
)

PLACEHOLDERS = {
    "app_url": "https://app.trakt.tv/settings/apps/api",
    "redirect_url": MY_AUTH_CALLBACK_PATH,
}


class TraktFlowHandler(AbstractOAuth2FlowHandler, domain=DOMAIN):
    """Fragt die Client-ID ab und meldet bei Trakt an."""

    DOMAIN = DOMAIN

    _client_id: str

    @property
    def logger(self) -> logging.Logger:
        """Protokoll."""
        return logging.getLogger(__name__)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ersteinrichtung."""
        return await self._ask_client_id("user", "", user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Anmeldung abgelaufen."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neu anmelden, bei Bedarf mit neuer Client-ID."""
        current = self._get_reauth_entry().data[CONF_CLIENT_ID]
        return await self._ask_client_id("reauth_confirm", current, user_input)

    async def _ask_client_id(
        self, step_id: str, current: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        client_id = (user_input or {}).get(CONF_CLIENT_ID, "").strip()
        if client_id:
            self._client_id = client_id
            self.flow_impl = implementation(self.hass, client_id)
            return await self.async_step_auth()
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CLIENT_ID, default=current or vol.UNDEFINED
                    ): str
                }
            ),
            description_placeholders=PLACEHOLDERS,
        )

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        """Konto prüfen und speichern."""

        async def request(method: str, url: str, **kwargs: Any) -> Any:
            return await async_oauth2_request(
                self.hass, data["token"], method, url, **kwargs
            )

        try:
            user = (await create_api(request, self._client_id).settings())["user"]
        except (TraktError, ClientError, TimeoutError) as err:
            self.logger.error("Trakt-Konto nicht lesbar: %s", err)
            return self.async_abort(reason="cannot_connect")

        data = {**data, CONF_CLIENT_ID: self._client_id}
        await self.async_set_unique_id(user["ids"]["uuid"])
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=data
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=f"Trakt ({user['username']})", data=data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Optionen."""
        return TraktOptionsFlow()


class TraktOptionsFlow(OptionsFlowWithReload):
    """Zeitraum und Listenlänge."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen bearbeiten."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_DAYS, default=options.get(CONF_DAYS, DEFAULT_DAYS)
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=32)),
                    vol.Required(
                        CONF_MAX_ITEMS,
                        default=options.get(CONF_MAX_ITEMS, DEFAULT_MAX_ITEMS),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
                }
            ),
        )
