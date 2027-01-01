"""Konstanten für Mein Trakt."""

from datetime import timedelta

DOMAIN = "mein_trakt"

API_URL = "https://api.trakt.tv"
AUTHORIZE_URL = "https://auth.trakt.tv/oauth/authorize"
TOKEN_URL = "https://auth.trakt.tv/oauth/token"

CONF_CLIENT_ID = "client_id"
CONF_DAYS = "days"
CONF_MAX_ITEMS = "max_items"

DEFAULT_DAYS = 30
DEFAULT_MAX_ITEMS = 10

UPDATE_INTERVAL = timedelta(minutes=15)
IMAGE_URL = "/api/mein_trakt/bild/{key}"
