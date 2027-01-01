"""Mein Trakt: eigene Anbindung eines Trakt-Kontos."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session

from .auth import create_api, implementation
from .const import CONF_CLIENT_ID
from .coordinator import TraktConfigEntry, TraktCoordinator
from .images import DATA_IMAGES, ImageCache, ImageView

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: TraktConfigEntry) -> bool:
    """Konto einrichten."""
    if (images := hass.data.get(DATA_IMAGES)) is None:
        images = hass.data[DATA_IMAGES] = ImageCache(hass)
        hass.http.register_view(ImageView(images))
    await hass.async_add_executor_job(images.prepare)

    client_id = entry.data[CONF_CLIENT_ID]
    session = OAuth2Session(hass, entry, implementation(hass, client_id))
    coordinator = TraktCoordinator(
        hass, entry, create_api(session.async_request, client_id), images
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TraktConfigEntry) -> bool:
    """Konto entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
