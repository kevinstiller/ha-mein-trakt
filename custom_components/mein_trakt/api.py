"""Zugriff auf die Trakt-Schnittstelle, ohne Abhängigkeit zu Home Assistant."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from .const import API_URL

# (Pfad-URL, Parameter, Kopfzeilen) -> (Status, Kopfzeilen, JSON oder None)
type Fetch = Callable[
    [str, dict[str, str], dict[str, str]],
    Awaitable[tuple[int, Mapping[str, str], Any]],
]

PARALLEL_REQUESTS = 4
PAGE_SIZE = 250
MAX_PAGES = 100
FALLBACK_SHOWS = 30


class TraktError(Exception):
    """Trakt hat nicht wie erwartet geantwortet."""


class TraktAuthError(TraktError):
    """Die Anmeldung ist nicht mehr gültig."""


class TraktNoAccessError(TraktError):
    """Trakt gibt diesen Bereich für das Konto oder die App nicht frei."""


class TraktRateLimitError(TraktError):
    """Zu viele Abrufe."""

    def __init__(self, retry_after: int) -> None:
        """Wartezeit in Sekunden merken."""
        super().__init__(f"Abruflimit erreicht, neuer Versuch in {retry_after} s")
        self.retry_after = retry_after


@dataclass(frozen=True)
class Page:
    """Eine Ergebnisseite mit der Gesamtzahl, falls Trakt sie nennt."""

    items: list[dict[str, Any]]
    total: int


def _minutes(items: list[dict[str, Any]], key: str) -> int:
    """Wiedergaben mal Laufzeit; bei Serien die übliche Länge einer Folge."""
    return sum(item["plays"] * (item[key].get("runtime") or 0) for item in items)


class TraktApi:
    """Liest die Daten eines Trakt-Kontos."""

    def __init__(self, fetch: Fetch, client_id: str) -> None:
        """Zugriff vorbereiten."""
        self._fetch = fetch
        self._headers = {
            "Content-Type": "application/json",
            "User-Agent": "HomeAssistant-MeinTrakt/1.2.0",
            "trakt-api-key": client_id,
            "trakt-api-version": "2",
        }
        self._slots = asyncio.Semaphore(PARALLEL_REQUESTS)
        self._counted: tuple[Any, dict[str, Any]] | None = None

    async def _get(
        self, path: str, **params: str | int
    ) -> tuple[Any, Mapping[str, str]]:
        async with self._slots:
            status, headers, body = await self._fetch(
                f"{API_URL}{path}",
                {key: str(value) for key, value in params.items()},
                self._headers,
            )
        if status == 401:
            raise TraktAuthError("Trakt lehnt die Anmeldung ab")
        if status in (403, 404, 426):
            raise TraktNoAccessError(f"Trakt verweigert {path} (Status {status})")
        if status == 429:
            retry_after = headers.get("Retry-After", "")
            raise TraktRateLimitError(int(retry_after) if retry_after.isdigit() else 60)
        if status != 200:
            raise TraktError(f"Trakt antwortet auf {path} mit Status {status}")
        return body, headers

    async def settings(self) -> dict[str, Any]:
        """Kontodaten."""
        return (await self._get("/users/settings"))[0]

    async def stats(self) -> dict[str, Any]:
        """Statistik des Kontos.

        Die fertige Statistik gibt Trakt nur an VIP-Konten heraus, alle anderen
        bekommen Nullen. Dann wird wie auf der Trakt-Seite der Verlauf gezählt.
        """
        if (await self.settings())["user"]["vip"]:
            return (await self._get("/users/me/stats"))[0]

        activities, _ = await self._get("/sync/last_activities")
        state = (activities["movies"], activities["episodes"])
        if self._counted is None or self._counted[0] != state:
            self._counted = (state, await self._count_history())
        return self._counted[1]

    async def _count_history(self) -> dict[str, Any]:
        movies, shows, episodes = await asyncio.gather(
            self._watched("movies", "movie"),
            self._watched("shows", "show"),
            self._watched_episodes(),
        )
        total = max((item.get("total_count") or 0 for item in movies), default=0)
        if total > len(movies) or len(shows) != len(episodes):
            raise TraktNoAccessError("Trakt liefert den Verlauf nur unvollständig")
        return {
            "movies": {"watched": len(movies), "minutes": _minutes(movies, "movie")},
            "shows": {"watched": len(shows)},
            "episodes": {
                "watched": sum(
                    len(season) for show in episodes.values() for season in show.values()
                ),
                "minutes": _minutes(shows, "show"),
            },
        }

    async def _watched(self, kind: str, key: str) -> list[dict[str, Any]]:
        """Alle gesehenen Filme oder Serien mit Laufzeit."""
        found: dict[int, dict[str, Any]] = {}
        for page in range(1, MAX_PAGES + 1):
            items, _ = await self._get(
                f"/users/me/watched/{kind}", extended="full", page=page, limit=PAGE_SIZE
            )
            known = len(found)
            found |= {item[key]["ids"]["trakt"]: item for item in items}
            if len(found) == known:
                break
        return list(found.values())

    async def _watched_episodes(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Gesehene Folgen als Serie -> Staffel -> Folge."""
        found: dict[str, dict[str, dict[str, Any]]] = {}
        for page in range(1, MAX_PAGES + 1):
            shows, _ = await self._get(
                "/users/me/watched/shows", extended="min", page=page, limit=PAGE_SIZE
            )
            known = len(found)
            found |= shows
            if len(found) == known:
                break
        return found

    async def calendar(self, kind: str, start: date, days: int) -> list[dict[str, Any]]:
        """Eigener Kalender; kind ist 'shows' oder 'movies'."""
        path = f"/calendars/my/{kind}/{start.isoformat()}/{days}"
        return (await self._get(path, extended="full"))[0]

    async def movie_watchlist(self, limit: int) -> Page:
        """Filme auf der Watchlist, zuletzt hinzugefügte zuerst."""
        items, headers = await self._get(
            "/sync/watchlist/movies/added/desc", extended="full", page=1, limit=limit
        )
        total = headers.get("X-Pagination-Item-Count", "")
        return Page(items, int(total) if total.isdigit() else len(items))

    async def up_next(self, limit: int) -> list[dict[str, Any]]:
        """Nächste ungesehene Folge je Serie."""
        try:
            items, _ = await self._get(
                "/sync/progress/up_next", extended="full", page=1, limit=limit
            )
        except TraktNoAccessError:
            # Laut Trakt ist dieser Abruf nicht für jede App freigegeben.
            items = await self._up_next_from_history()
        return [item for item in items if item["progress"].get("next_episode")][:limit]

    async def _up_next_from_history(self) -> list[dict[str, Any]]:
        watched, _ = await self._get(
            "/sync/watched/shows", extended="full", page=1, limit=250
        )
        dropped, _ = await self._get(
            "/users/hidden/dropped", type="show", page=1, limit=250
        )
        hidden = {item["show"]["ids"]["trakt"] for item in dropped}
        shows = sorted(
            (item for item in watched if item["show"]["ids"]["trakt"] not in hidden),
            key=lambda item: item.get("last_watched_at") or "",
            reverse=True,
        )[:FALLBACK_SHOWS]
        progress = await asyncio.gather(
            *(
                self._get(
                    f"/shows/{item['show']['ids']['trakt']}/progress/watched",
                    extended="full",
                )
                for item in shows
            )
        )
        return [
            {"show": item["show"], "progress": body}
            for item, (body, _) in zip(shows, progress, strict=True)
        ]

    async def translation(self, path: str, language: str) -> dict[str, Any]:
        """Übersetzter Titel und Text; leer, wenn es keine Übersetzung gibt."""
        found, _ = await self._get(f"{path}/translations", language=language)
        matches = [item for item in found if item.get("language") == language]
        # Bei regionalen Varianten die des Stammlandes nehmen (de/de vor de/at).
        matches.sort(key=lambda item: item.get("country") != language)
        return matches[0] if matches else {}
