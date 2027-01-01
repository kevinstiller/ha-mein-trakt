"""Wandelt Trakt-Antworten in das Format der Upcoming Media Card um."""

from collections.abc import Callable
from datetime import date, datetime, tzinfo
from typing import Any

type Translate = Callable[[str], dict[str, Any]]
type ImageLink = Callable[[str | None], str | None]


def show_path(show: dict[str, Any]) -> str:
    """Abrufpfad einer Serie."""
    return f"/shows/{show['ids']['trakt']}"


def episode_path(show: dict[str, Any], episode: dict[str, Any]) -> str:
    """Abrufpfad einer Folge."""
    return f"{show_path(show)}/seasons/{episode['season']}/episodes/{episode['number']}"


def movie_path(movie: dict[str, Any]) -> str:
    """Abrufpfad eines Films."""
    return f"/movies/{movie['ids']['trakt']}"


def upcoming(
    items: list[dict[str, Any]], key: str, today: date, zone: tzinfo
) -> list[dict[str, Any]]:
    """Nur Einträge ab heute (Ortszeit), nach Datum sortiert."""
    return sorted(
        (item for item in items if item.get(key) and _day(item[key], zone) >= today),
        key=lambda item: item[key],
    )


def _day(value: str, zone: tzinfo) -> date:
    if "T" not in value:
        return date.fromisoformat(value)
    return datetime.fromisoformat(value).astimezone(zone).date()


def _image(media: dict[str, Any], kind: str) -> str | None:
    found = (media.get("images") or {}).get(kind) or []
    return found[0] if found else None


def _common(media: dict[str, Any], link: ImageLink) -> dict[str, Any]:
    rating = media.get("rating")
    return {
        "poster": link(_image(media, "poster")),
        "fanart": link(_image(media, "fanart")),
        "rating": f"★ {rating:.1f}" if rating else "",
        "genres": ", ".join(media.get("genres") or []),
    }


def episode_entry(
    show: dict[str, Any], episode: dict[str, Any], translate: Translate, link: ImageLink
) -> dict[str, Any]:
    """Eintrag für eine Folge."""
    text = translate(episode_path(show, episode))
    slug = show["ids"]["slug"]
    season, number = episode["season"], episode["number"]
    return {
        **_common(show, link),
        "title": translate(show_path(show)).get("title") or show["title"],
        "episode": text.get("title") or episode.get("title") or "",
        "number": f"S{season:02d}E{number:02d}",
        "airdate": episode.get("first_aired") or "",
        "summary": text.get("overview") or episode.get("overview") or "",
        "runtime": episode.get("runtime") or show.get("runtime") or "",
        "studio": show.get("network") or "",
        "deep_link": f"https://trakt.tv/shows/{slug}/seasons/{season}/episodes/{number}",
    }


def movie_entry(
    movie: dict[str, Any], released: str | None, translate: Translate, link: ImageLink
) -> dict[str, Any]:
    """Eintrag für einen Film."""
    text = translate(movie_path(movie))
    return {
        **_common(movie, link),
        "title": text.get("title") or movie["title"],
        "airdate": released or "",
        "summary": text.get("overview") or movie.get("overview") or "",
        "runtime": movie.get("runtime") or "",
        "deep_link": f"https://trakt.tv/movies/{movie['ids']['slug']}",
    }


EPISODE_LAYOUT = {
    "title_default": "$title",
    "line1_default": "$episode",
    "line2_default": "$release",
    "line3_default": "$number - $studio",
    "line4_default": "$runtime - $rating",
    "icon": "mdi:television-classic",
}
MOVIE_LAYOUT = {
    "title_default": "$title",
    "line1_default": "$release",
    "line2_default": "$genres",
    "line3_default": "$runtime - $rating",
    "line4_default": "",
    "icon": "mdi:movie-open",
}
