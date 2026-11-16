from io import BytesIO, StringIO, TextIOWrapper
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.management import CommandError, call_command
from django.test import TestCase

from ..management.commands.import_steam import (
    fetch_json,
    image_url,
    release_date,
)
from ..models import Game

MODULE = "GameShelf.management.commands.import_steam"
COVER = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/620/header.jpg"


def details(appid=620, **changes):
    return {
        str(appid): {
            "success": True,
            "data": {
                "steam_appid": appid,
                "type": "game",
                "name": "Portal 2",
                "short_description": "<p>Puzzles &amp; portals</p>",
                "header_image": COVER,
                "developers": ["Valve"],
                "genres": [{"description": "Action"}],
                "release_date": {"date": "18 Apr, 2011"},
                **changes,
            },
        }
    }


class SteamImportTests(TestCase):
    @patch(MODULE + ".fetch_json")
    def test_unicode_title_does_not_crash_windows_console(self, fetch):
        title = "\u6e38\u620f \U0001f3ae"
        fetch.side_effect = [{"620": {"appid": 620}}, details(name=title)]
        output = TextIOWrapper(BytesIO(), encoding="cp1250", errors="strict")
        call_command("import_steam", stdout=output, stderr=StringIO())
        output.flush()
        self.assertEqual(Game.objects.get(steam_app_id=620).title, title)

    def run_import(self, **options):
        call_command(
            "import_steam", stdout=StringIO(), stderr=StringIO(), **options
        )

    @patch(MODULE + ".fetch_json")
    def test_import_and_rerun_preserve_edits_and_use_external_images(
        self, fetch
    ):
        listing = {"620": {"appid": 620}}
        fetch.side_effect = [listing, details(), listing]
        self.run_import()
        game = Game.objects.get(steam_app_id=620)
        self.assertEqual(game.cover_url, COVER)
        self.assertFalse(game.cover)
        self.assertEqual(game.description, "Puzzles & portals")
        self.assertEqual(game.release_date.isoformat(), "2011-04-18")
        self.assertEqual(game.studio.name, "Valve")
        self.assertTrue(game.genres.filter(slug="action").exists())
        game.title = "My title"
        game.save()
        self.run_import()
        game.refresh_from_db()
        self.assertEqual(game.title, "My title")
        self.assertEqual(Game.objects.count(), 1)
        self.assertEqual(fetch.call_count, 3)
        self.assertContains(self.client.get(f"/games/{game.pk}/"), COVER)

    @patch(MODULE + ".time.sleep")
    @patch(MODULE + ".fetch_json")
    def test_skips_invalid_ids_dlc_and_missing_games(self, fetch, sleep):
        fetch.side_effect = [
            {
                "a": None,
                "b": {"appid": True},
                "c": {"appid": 1},
                "d": {"appid": 2},
                "e": {"appid": 3},
            },
            {"1": {"success": False}},
            details(2, type="dlc"),
            details(3),
        ]
        self.run_import()
        self.assertEqual(
            list(Game.objects.values_list("steam_app_id", flat=True)), [3]
        )
        self.assertEqual(sleep.call_count, 2)

    @patch(MODULE + ".time.sleep")
    @patch(MODULE + ".fetch_json")
    def test_network_failure_preserves_completed_games(self, fetch, sleep):
        fetch.side_effect = [
            {"1": {"appid": 1}, "2": {"appid": 2}},
            details(1),
            CommandError("Unavailable"),
        ]
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertTrue(Game.objects.filter(steam_app_id=1).exists())

    @patch(MODULE + ".fetch_json")
    def test_limit_and_validation(self, fetch):
        for options in (
            {"limit": 0},
            {"limit": 1001},
            {"delay": 0},
            {"delay": float("nan")},
        ):
            with self.assertRaises(CommandError):
                self.run_import(**options)
        fetch.assert_not_called()
        fetch.side_effect = [{"1": {"appid": 1}, "2": {"appid": 2}}, details(1)]
        self.run_import(limit=1)
        self.assertEqual(Game.objects.count(), 1)

    def test_images_and_uncertain_dates(self):
        self.assertEqual(
            image_url("https://steamstatic.com.evil.test/a.jpg"), ""
        )
        self.assertEqual(image_url("http://shared.steamstatic.com/a.jpg"), "")
        self.assertIsNone(release_date({"date": "2027", "coming_soon": True}))
        self.assertIsNone(release_date({"date": "Q1 2027"}))

    @patch(MODULE + ".time.sleep")
    @patch(MODULE + ".urlopen")
    def test_http_429_retries_and_json_is_decoded(self, open_url, sleep):
        open_url.side_effect = [
            HTTPError(
                "https://example.test", 429, "Busy", {"Retry-After": "5"}, None
            ),
            BytesIO(b'{"ok": true}'),
        ]
        self.assertEqual(fetch_json("https://example.test"), {"ok": True})
        sleep.assert_called_once_with(5)

    @patch(MODULE + ".time.sleep")
    @patch(MODULE + ".urlopen", side_effect=URLError("offline"))
    def test_connection_retries_are_bounded(self, open_url, sleep):
        with self.assertRaises(CommandError):
            fetch_json("https://example.test")
        self.assertEqual(open_url.call_count, 3)
