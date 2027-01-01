"""Regelmäßiger Abruf der Trakt-Daten."""

import asyncio
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from aiohttp import ClientError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import media
from .api import (
    Page,
    TraktApi,
    TraktAuthError,
    TraktError,
    TraktNoAccessError,
    TraktRateLimitError,
)
from .const import (
    CONF_DAYS,
    CONF_MAX_ITEMS,
    DEFAULT_DAYS,
    DEFAULT_MAX_ITEMS,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .images import ImageCache

_LOGGER = logging.getLogger(__name__)

type TraktConfigEntry = ConfigEntry[TraktCoordinator]


@dataclass(frozen=True)
class MediaList:
    """Anzahl und Einträge eines Listen-Sensors."""

    total: int
    entries: list[dict[str, Any]]


@dataclass(frozen=True)
class TraktData:
    """Stand eines Abrufs; None steht für einen nicht freigegebenen Bereich."""

    upcoming_episodes: MediaList | None
    upcoming_movies: MediaList | None
    up_next: MediaList | None
    movie_watchlist: MediaList | None
    stats: dict[str, Any] | None


class TraktCoordinator(DataUpdateCoordinator[TraktData]):
    """Holt alle Bereiche gemeinsam."""

    config_entry: TraktConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: TraktConfigEntry,
        api: TraktApi,
        images: ImageCache,
    ) -> None:
        """Abruf vorbereiten."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._api = api
        self._images = images
        self._days: int = entry.options.get(CONF_DAYS, DEFAULT_DAYS)
        self._max_items: int = entry.options.get(CONF_MAX_ITEMS, DEFAULT_MAX_ITEMS)
        self._language = hass.config.language.split("-")[0]
        self._translations: dict[str, dict[str, Any]] = {}
        self._denied: set[str] = set()

    async def _async_update_data(self) -> TraktData:
        try:
            return await self._load()
        except (ConfigEntryAuthFailed, UpdateFailed):
            raise
        except TraktAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TraktRateLimitError as err:
            raise UpdateFailed(str(err), retry_after=err.retry_after) from err
        except (TraktError, ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Trakt nicht erreichbar: {err}") from err

    async def _load(self) -> TraktData:
        today = dt_util.start_of_local_day()
        zone = dt_util.get_default_time_zone()
        # Trakt rechnet in UTC, der Tag beginnt dort je nach Zeitzone früher.
        start = dt_util.as_utc(today).date()
        days = self._days + 1

        episodes, movies, up_next, watchlist, stats = await asyncio.gather(
            self._section("Serienkalender", self._api.calendar("shows", start, days)),
            self._section("Filmkalender", self._api.calendar("movies", start, days)),
            self._section("Als Nächstes", self._api.up_next(self._max_items)),
            self._section("Watchlist", self._api.movie_watchlist(self._max_items)),
            self._section("Statistik", self._api.stats()),
        )
        if all(x is None for x in (episodes, movies, up_next, watchlist, stats)):
            raise UpdateFailed("Trakt gibt keinen Bereich frei, bitte Client-ID prüfen")

        if episodes is not None:
            episodes = media.upcoming(episodes, "first_aired", today.date(), zone)
        if movies is not None:
            movies = media.upcoming(movies, "released", today.date(), zone)

        shown_episodes = [
            (item["show"], {**item["episode"], "first_aired": item["first_aired"]})
            for item in (episodes or [])[: self._max_items]
        ]
        next_episodes = [
            (item["show"], item["progress"]["next_episode"]) for item in up_next or []
        ]
        shown_movies = [
            (item["movie"], item["released"])
            for item in (movies or [])[: self._max_items]
        ]
        listed_movies = [
            (item["movie"], item["movie"].get("released"))
            for item in (watchlist or Page([], 0)).items
        ]

        await self._translate(
            [
                target
                for show, episode in shown_episodes + next_episodes
                for target in (
                    (media.show_path(show), show),
                    (media.episode_path(show, episode), episode),
                )
            ]
            + [(media.movie_path(m), m) for m, _ in shown_movies + listed_movies]
        )

        def episode_list(
            pairs: list[tuple[dict[str, Any], dict[str, Any]]], total: int
        ) -> MediaList:
            return MediaList(
                total,
                [
                    media.EPISODE_LAYOUT,
                    *(
                        media.episode_entry(show, ep, self._text, self._images.link)
                        for show, ep in pairs
                    ),
                ],
            )

        def movie_list(
            pairs: list[tuple[dict[str, Any], str | None]], total: int
        ) -> MediaList:
            return MediaList(
                total,
                [
                    media.MOVIE_LAYOUT,
                    *(
                        media.movie_entry(m, released, self._text, self._images.link)
                        for m, released in pairs
                    ),
                ],
            )

        return TraktData(
            upcoming_episodes=None
            if episodes is None
            else episode_list(shown_episodes, len(episodes)),
            upcoming_movies=None
            if movies is None
            else movie_list(shown_movies, len(movies)),
            up_next=None
            if up_next is None
            else episode_list(next_episodes, len(next_episodes)),
            movie_watchlist=None
            if watchlist is None
            else movie_list(listed_movies, watchlist.total),
            stats=stats,
        )

    async def _section[T](self, name: str, request: Awaitable[T]) -> T | None:
        """Ein gesperrter Bereich soll die übrigen nicht mitreißen."""
        try:
            result = await request
        except TraktNoAccessError as err:
            if name not in self._denied:
                self._denied.add(name)
                _LOGGER.warning("%s ist nicht verfügbar: %s", name, err)
            return None
        self._denied.discard(name)
        return result

    def _text(self, path: str) -> dict[str, Any]:
        return self._translations.get(path, {})

    async def _translate(self, targets: list[tuple[str, dict[str, Any]]]) -> None:
        """Fehlende Übersetzungen holen und nicht mehr gebrauchte vergessen."""
        wanted = dict(targets)
        self._translations = {
            path: text for path, text in self._translations.items() if path in wanted
        }
        if self._language == "en":
            return

        async def load(path: str) -> None:
            try:
                text = await self._api.translation(path, self._language)
            except (ConfigEntryAuthFailed, TraktAuthError):
                raise
            except (TraktError, ClientError, TimeoutError) as err:
                # Dann bleibt der Originaltitel; der nächste Abruf versucht es neu.
                _LOGGER.debug("Keine Übersetzung für %s: %s", path, err)
                return
            self._translations[path] = text

        await asyncio.gather(
            *(
                load(path)
                for path, item in wanted.items()
                if path not in self._translations
                and self._language
                in (item.get("available_translations") or [self._language])
            )
        )
