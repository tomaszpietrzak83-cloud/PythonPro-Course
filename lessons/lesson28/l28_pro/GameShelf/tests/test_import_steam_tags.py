from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase

from ..management.commands.import_steam_tags import get_tag, save_tags, top_tags
from ..models import Game, Tag

MODULE = "GameShelf.management.commands.import_steam_tags"


class SteamTagsTests(TestCase):
    def setUp(self):
        self.game = Game.objects.create(title="Portal 2", steam_app_id=620)

    def run_import(self, **options):
        call_command("import_steam_tags", stdout=StringIO(), stderr=StringIO(), **options)

    def test_ranks_votes_and_selects_ten_distinct_names(self):
        tags = {f"Tag {i}": i for i in range(1, 15)}
        tags.update({"Bad": True, "Negative": -1, "Text": "100", "": 500})
        self.assertEqual(top_tags({"appid": 620, "tags": tags}, 620),
                         [f"Tag {i}" for i in range(14, 4, -1)])

    def test_case_variants_are_not_counted_twice(self):
        self.assertEqual(top_tags({"appid": 620, "tags": {"Co-op": 9, "co-op": 8}}, 620), ["Co-op"])

    @patch(MODULE + ".fetch_json")
    def test_import_resumes_and_preserves_manual_tags(self, fetch):
        manual = Tag.objects.create(name="My tag", slug="my-tag")
        self.game.tags.add(manual)
        fetch.return_value = {"appid": 620, "tags": {"Puzzle": 400, "Co-op": 300}}
        self.run_import()
        self.run_import()
        fetch.assert_called_once()
        self.game.refresh_from_db()
        self.assertIsNotNone(self.game.steam_tags_imported_at)
        self.assertSetEqual(set(self.game.tags.values_list("name", flat=True)), {"My tag", "Puzzle", "Co-op"})
        self.run_import(refresh=True)
        self.assertEqual(self.game.tags.count(), 3)

    @patch(MODULE + ".fetch_json")
    def test_invalid_payload_does_not_mark_game_complete(self, fetch):
        fetch.return_value = {"appid": 999, "tags": {"Puzzle": 5}}
        self.run_import()
        self.game.refresh_from_db()
        self.assertIsNone(self.game.steam_tags_imported_at)
        self.assertEqual(self.game.tags.count(), 0)

    @patch(MODULE + ".fetch_json")
    def test_empty_source_is_recorded_without_removing_manual_tags(self, fetch):
        manual = Tag.objects.create(name="Manual", slug="manual")
        self.game.tags.add(manual)
        fetch.return_value = {"appid": 620, "tags": []}
        self.run_import()
        self.game.refresh_from_db()
        self.assertIsNotNone(self.game.steam_tags_imported_at)
        self.assertTrue(self.game.tags.filter(pk=manual.pk).exists())

    def test_reuses_case_insensitive_name_and_handles_slug_collisions(self):
        original = Tag.objects.create(name="A B", slug="a-b")
        self.assertEqual(get_tag("a b"), original)
        different = get_tag("A+B")
        self.assertNotEqual(original.slug, different.slug)
        self.assertEqual(get_tag("A+B"), different)

    def test_imported_tags_filter_html_and_api(self):
        save_tags(self.game, ["Puzzle"])
        other = Game.objects.create(title="Other", steam_app_id=999)
        page = self.client.get("/games/", {"tag": "puzzle"})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(list(page.context["games"]), [self.game])
        data = self.client.get("/api/v1/games/", {"tag": "puzzle"}).json()
        self.assertEqual([item["id"] for item in data], [self.game.pk])
        self.assertNotEqual(other.pk, self.game.pk)

    @patch(MODULE + ".time.sleep")
    @patch(MODULE + ".fetch_json")
    def test_failure_keeps_completed_game_for_resume(self, fetch, sleep):
        second = Game.objects.create(title="Second", steam_app_id=999)
        fetch.side_effect = [{"appid": 620, "tags": {"Puzzle": 5}}, CommandError("Offline")]
        with self.assertRaises(CommandError):
            self.run_import()
        self.game.refresh_from_db()
        second.refresh_from_db()
        self.assertIsNotNone(self.game.steam_tags_imported_at)
        self.assertIsNone(second.steam_tags_imported_at)
        sleep.assert_called_once_with(1.1)

    @patch(MODULE + ".fetch_json")
    def test_limit_and_validation(self, fetch):
        for options in ({"limit": 0}, {"delay": 0}, {"delay": float("nan")}):
            with self.assertRaises(CommandError):
                self.run_import(**options)
        fetch.assert_not_called()
        Game.objects.create(title="Second", steam_app_id=999)
        Game.objects.create(title="Not Steam")
        fetch.return_value = {"appid": 620, "tags": {"Puzzle": 5}}
        self.run_import(limit=1)
        fetch.assert_called_once()
