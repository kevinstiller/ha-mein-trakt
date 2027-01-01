"""Zwischenspeicher für Trakt-Bilder; Trakt verbietet das direkte Einbinden."""

import asyncio
from hashlib import sha256
from pathlib import Path
import time

from aiohttp import ClientError, ClientTimeout, web
from yarl import URL

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, IMAGE_URL

MAX_BYTES = 5 * 1024 * 1024
MAX_AGE = 60 * 24 * 60 * 60


class ImageCache:
    """Kennt die Bilder der aktuellen Einträge und hält sie auf der Platte vor."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Zwischenspeicher vorbereiten."""
        self._hass = hass
        self._folder = Path(hass.config.cache_path(DOMAIN))
        self._known: dict[str, URL] = {}
        self._downloads = asyncio.Semaphore(4)

    def link(self, address: str | None) -> str | None:
        """Lokale Adresse für ein Trakt-Bild."""
        if not address:
            return None
        url = URL(address if "://" in address else f"https://{address}")
        if url.scheme != "https" or not (url.host or "").endswith(".trakt.tv"):
            return None
        key = sha256(str(url).encode()).hexdigest()[:32]
        self._known[key] = url
        return IMAGE_URL.format(key=key)

    def prepare(self) -> None:
        """Ordner anlegen und lange nicht erneuerte Bilder entfernen."""
        self._folder.mkdir(parents=True, exist_ok=True)
        for file in self._folder.glob("*.webp"):
            if time.time() - file.stat().st_mtime > MAX_AGE:
                file.unlink(missing_ok=True)

    async def load(self, key: str) -> bytes | None:
        """Bild liefern; nur Schlüssel, die link() vergeben hat."""
        if (url := self._known.get(key)) is None:
            return None
        file = self._folder / f"{key}.webp"
        async with self._downloads:
            if data := await self._hass.async_add_executor_job(_read, file):
                return data
            try:
                async with async_get_clientsession(self._hass).get(
                    url, timeout=ClientTimeout(total=20), allow_redirects=False
                ) as response:
                    if (
                        response.status != 200
                        or not response.content_type.startswith("image/")
                        or (response.content_length or 0) > MAX_BYTES
                    ):
                        return None
                    data = await response.read()
            except (ClientError, TimeoutError):
                return None
            await self._hass.async_add_executor_job(_write, file, data)
            return data


def _read(file: Path) -> bytes | None:
    return file.read_bytes() if file.exists() else None


def _write(file: Path, data: bytes) -> None:
    partial = file.with_suffix(".teil")
    partial.write_bytes(data)
    partial.replace(file)


DATA_IMAGES: HassKey[ImageCache] = HassKey(DOMAIN)


class ImageView(HomeAssistantView):
    """Liefert Bilder ans Dashboard; <img> kann keine Anmeldung mitschicken."""

    url = IMAGE_URL
    name = "api:mein_trakt:bild"
    requires_auth = False

    def __init__(self, images: ImageCache) -> None:
        """Zwischenspeicher merken."""
        self._images = images

    async def get(self, request: web.Request, key: str) -> web.Response:
        """Ein Bild ausliefern."""
        if (data := await self._images.load(key)) is None:
            return web.Response(status=404)
        return web.Response(
            body=data,
            content_type="image/webp",
            headers={
                "Cache-Control": "public, max-age=2592000",
                "X-Content-Type-Options": "nosniff",
            },
        )
