"""Minimale Platzhalter für Home Assistant, damit die echte Logik lokal läuft."""

from datetime import UTC, datetime
from pathlib import Path
import sys
import types
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2027, 1, 1, 14, 0, tzinfo=BERLIN)


class _Any:
    def __init__(self, *args, **kwargs):
        pass

    def __class_getitem__(cls, item):
        return cls


class ClientError(Exception):
    pass


class ConfigEntryAuthFailed(Exception):
    pass


class UpdateFailed(Exception):
    def __init__(self, *args, retry_after=None):
        super().__init__(*args)
        self.retry_after = retry_after


class Coordinator(_Any):
    def __init__(self, hass, logger, **kwargs):
        self.hass = hass


class Url(str):
    scheme = property(lambda self: urlsplit(self).scheme)
    host = property(lambda self: urlsplit(self).hostname)


def module(name, **content):
    mod = types.ModuleType(name)
    mod.__dict__.update(content)
    mod.__path__ = []
    sys.modules[name] = mod
    parent, _, child = name.rpartition(".")
    if parent:
        setattr(sys.modules[parent], child, mod)


module("aiohttp", ClientError=ClientError, ClientTimeout=_Any, web=types.SimpleNamespace(Request=_Any, Response=_Any))
module("yarl", URL=Url)
module("homeassistant")
module("homeassistant.config_entries", ConfigEntry=_Any)
module("homeassistant.core", HomeAssistant=_Any)
module("homeassistant.exceptions", ConfigEntryAuthFailed=ConfigEntryAuthFailed)
module("homeassistant.util")
module("homeassistant.util.hass_dict", HassKey=_Any)
module(
    "homeassistant.util.dt",
    start_of_local_day=lambda: NOW.replace(hour=0, minute=0),
    as_utc=lambda value: value.astimezone(UTC),
    get_default_time_zone=lambda: BERLIN,
)
module("homeassistant.helpers")
module("homeassistant.helpers.aiohttp_client", async_get_clientsession=None)
module("homeassistant.helpers.http", HomeAssistantView=object)
module("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=Coordinator, UpdateFailed=UpdateFailed)

root = Path(__file__).parents[1] / "custom_components"
module("custom_components")
sys.modules["custom_components"].__path__ = [str(root)]
# Das Paket ohne __init__.py laden, das braucht ein echtes Home Assistant.
module("custom_components.mein_trakt")
sys.modules["custom_components.mein_trakt"].__path__ = [str(root / "mein_trakt")]
