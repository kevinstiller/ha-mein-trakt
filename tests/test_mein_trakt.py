"""Tests mit nachgestellten Trakt-Antworten: python -m unittest discover tests"""

import types
import unittest

import stubs  # noqa: F401  (muss vor der Integration geladen werden)

from custom_components.mein_trakt.api import TraktApi
from custom_components.mein_trakt.coordinator import TraktCoordinator
from custom_components.mein_trakt.images import ImageCache

SHOW = {
    "title": "The Show", "ids": {"trakt": 1, "slug": "the-show"}, "network": "ARD",
    "rating": 8.26, "genres": ["drama"], "available_translations": ["de", "en"],
    "images": {"poster": ["walter-r2.trakt.tv/images/p.webp"], "fanart": []},
}
DROPPED = {"title": "Weg", "ids": {"trakt": 9, "slug": "weg"}, "available_translations": ["en"]}
MOVIE = {"title": "The Movie", "ids": {"trakt": 5, "slug": "the-movie"}, "released": "2020-05-01", "available_translations": ["en"]}


def episode(number):
    return {"season": 1, "number": number, "title": f"Ep {number}", "ids": {}, "runtime": 45, "available_translations": ["en"]}


STATS = {"movies": {"watched": 3, "minutes": 300}, "shows": {"watched": 2}, "episodes": {"watched": 7, "minutes": 315}}
HISTORY = {
    ("movies", "full"): [{"plays": n, "total_count": 3, "movie": {"ids": {"trakt": n}, "runtime": 100}} for n in (1, 2, 3)],
    ("shows", "full"): [
        {"plays": 4, "show": {"ids": {"trakt": 1}, "runtime": 45}},
        {"plays": 1, "show": {"ids": {"trakt": 9}, "runtime": None}}],
    ("shows", "min"): {"1": {"10": {"100": ["a", "b"], "101": ["a"]}, "11": {"102": ["a"]}}, "9": {"90": {"900": ["a"]}}},
}


def answers():
    """Pfadanfang -> (Status, Kopfzeilen, Antwort)."""
    return {
        "/calendars/my/shows/2026-12-31/31": (200, {}, [
            {"first_aired": "2027-01-02T20:00:00.000Z", "episode": episode(3), "show": SHOW},
            # 23:30 UTC am 31.12. ist in Berlin schon der 1.1.
            {"first_aired": "2026-12-31T23:30:00.000Z", "episode": episode(2), "show": SHOW},
            {"first_aired": "2026-12-31T20:00:00.000Z", "episode": episode(1), "show": SHOW},
        ]),
        "/calendars/my/movies/2026-12-31/31": (200, {}, [
            {"released": "2026-12-31", "movie": MOVIE}, {"released": "2027-01-01", "movie": MOVIE}]),
        "/sync/progress/up_next": (200, {}, [
            {"show": SHOW, "progress": {"next_episode": episode(4)}},
            {"show": SHOW, "progress": {"next_episode": None}}]),
        "/sync/watchlist/movies/added/desc": (200, {"X-Pagination-Item-Count": "42"}, [{"type": "movie", "movie": MOVIE}]),
        "/users/settings": (200, {}, {"user": {"vip": True}}),
        "/sync/last_activities": (200, {}, {"movies": {"watched_at": "a"}, "episodes": {"watched_at": "a"}}),
        "/users/me/stats": (200, {}, STATS),
        "/shows/1/translations": (200, {}, [
            {"language": "de", "country": "at", "title": "Die Österreich-Serie"},
            {"language": "de", "country": "de", "title": "Die Serie"}]),
        "/sync/watched/shows": (200, {}, [
            {"last_watched_at": "2026-01-01T00:00:00Z", "show": SHOW},
            {"last_watched_at": "2026-12-01T00:00:00Z", "show": DROPPED}]),
        "/users/hidden/dropped": (200, {}, [{"show": DROPPED}]),
        "/shows/1/progress/watched": (200, {}, {"next_episode": episode(8)}),
    }


class Test(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.answers = answers()
        self.calls = []
        self.history = dict(HISTORY)

        async def fetch(url, params, headers):
            self.assertEqual(headers["trakt-api-key"], "meine-id")
            self.assertEqual(headers["trakt-api-version"], "2")
            path = url.removeprefix("https://api.trakt.tv")
            self.calls.append(path)
            if path.startswith("/users/me/watched/"):
                return 200, {}, self.history_page(path.rpartition("/")[2], params)
            return self.answers[path]

        hass = types.SimpleNamespace(config=types.SimpleNamespace(language="de", cache_path=lambda name: name))
        entry = types.SimpleNamespace(options={})
        self.images = ImageCache(hass)
        self.coordinator = TraktCoordinator(hass, entry, TraktApi(fetch, "meine-id"), self.images)

    def history_page(self, kind, params):
        """Seiten zu je zwei Einträgen, danach leer."""
        items = self.history[kind, params["extended"]]
        part = slice((int(params["page"]) - 1) * 2, int(params["page"]) * 2)
        return dict(list(items.items())[part]) if isinstance(items, dict) else items[part]

    def without_vip(self):
        self.answers["/users/settings"] = (200, {}, {"user": {"vip": False}})

    async def load(self):
        return await self.coordinator._async_update_data()

    async def test_all_sections(self):
        data = await self.load()
        self.assertEqual(data.upcoming_episodes.total, 2)
        layout, first, second = data.upcoming_episodes.entries
        self.assertEqual(layout["title_default"], "$title")
        self.assertEqual((first["number"], second["number"]), ("S01E02", "S01E03"))
        self.assertEqual(first["title"], "Die Serie")
        self.assertEqual(first["episode"], "Ep 2")
        self.assertEqual(first["rating"], "★ 8.3")
        self.assertTrue(first["poster"].startswith("/api/mein_trakt/bild/"))
        self.assertIsNone(first["fanart"])
        self.assertEqual(data.upcoming_movies.total, 1)
        self.assertEqual(data.up_next.total, 1)
        self.assertEqual(data.up_next.entries[1]["number"], "S01E04")
        self.assertEqual(data.movie_watchlist.total, 42)
        self.assertEqual(data.movie_watchlist.entries[1]["title"], "The Movie")
        self.assertEqual(data.stats, STATS)

    async def test_translation_is_fetched_once(self):
        await self.load()
        await self.load()
        self.assertEqual(self.calls.count("/shows/1/translations"), 1)
        self.assertNotIn("/movies/5/translations", self.calls)

    async def test_missing_translation_keeps_original(self):
        self.answers["/shows/1/translations"] = (500, {}, None)
        data = await self.load()
        self.assertEqual(data.upcoming_episodes.entries[1]["title"], "The Show")

    async def test_up_next_fallback_skips_dropped(self):
        self.answers["/sync/progress/up_next"] = (403, {}, None)
        data = await self.load()
        self.assertEqual([e["number"] for e in data.up_next.entries[1:]], ["S01E08"])
        self.assertNotIn("/shows/9/progress/watched", self.calls)

    async def test_denied_section_keeps_the_rest(self):
        self.answers["/users/me/stats"] = (426, {}, None)
        with self.assertLogs(level="WARNING") as logs:
            data = await self.load()
            await self.load()
        self.assertIsNone(data.stats)
        self.assertEqual(data.upcoming_episodes.total, 2)
        self.assertEqual(len(logs.records), 1)

    async def test_everything_denied_fails(self):
        self.answers = {path: (403, {}, None) for path in self.answers}
        with self.assertLogs(level="WARNING"), self.assertRaises(stubs.UpdateFailed):
            await self.load()

    async def test_without_vip_counts_history(self):
        self.without_vip()
        data = await self.load()
        self.assertEqual(data.stats, {
            "movies": {"watched": 3, "minutes": 600},
            "shows": {"watched": 2},
            "episodes": {"watched": 4, "minutes": 180},
        })
        self.assertNotIn("/users/me/stats", self.calls)

    async def test_history_is_counted_again_only_after_changes(self):
        self.without_vip()
        await self.load()
        count = self.calls.count("/users/me/watched/movies")
        await self.load()
        self.assertEqual(self.calls.count("/users/me/watched/movies"), count)
        self.answers["/sync/last_activities"] = (200, {}, {"movies": {"watched_at": "b"}, "episodes": {"watched_at": "a"}})
        await self.load()
        self.assertEqual(self.calls.count("/users/me/watched/movies"), 2 * count)

    async def test_truncated_history_gives_no_wrong_numbers(self):
        self.without_vip()
        self.history["movies", "full"] = HISTORY["movies", "full"][:2]
        with self.assertLogs(level="WARNING"):
            self.assertIsNone((await self.load()).stats)

    async def test_pages_ignored_by_trakt_do_not_loop(self):
        self.without_vip()
        self.history_page = lambda kind, params: HISTORY[kind, params["extended"]]
        self.assertEqual((await self.load()).stats["movies"]["watched"], 3)

    async def test_expired_sign_in(self):
        self.answers["/users/me/stats"] = (401, {}, None)
        with self.assertRaises(stubs.ConfigEntryAuthFailed):
            await self.load()

    async def test_rate_limit_waits_as_told(self):
        self.answers["/users/me/stats"] = (429, {"Retry-After": "120"}, None)
        with self.assertRaises(stubs.UpdateFailed) as caught:
            await self.load()
        self.assertEqual(caught.exception.retry_after, 120)

    async def test_empty_account(self):
        for path in self.answers:
            if path not in ("/users/me/stats", "/users/settings"):
                self.answers[path] = (200, {}, [])
        data = await self.load()
        self.assertEqual(data.up_next.total, 0)
        self.assertEqual(len(data.upcoming_movies.entries), 1)

    async def test_images_only_from_trakt(self):
        self.assertIsNone(self.images.link("http://a.trakt.tv/x.webp"))
        self.assertIsNone(self.images.link("https://trakt.tv.example.com/x.webp"))
        self.assertIsNone(self.images.link("https://192.0.2.1/x"))
        self.assertIsNone(await self.images.load("unbekannt"))


if __name__ == "__main__":
    unittest.main()
