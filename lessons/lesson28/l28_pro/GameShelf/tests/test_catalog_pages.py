from django.test import TestCase
from django.urls import reverse

from ..models import Game, Genre, Tag


class CatalogPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        games = Game.objects.bulk_create(
            [Game(title=f"Orbit {number:02d}") for number in range(26)]
        )
        Genre.objects.get(slug="action").games.add(*games)
        Tag.objects.get(slug="singleplayer").games.add(*games)
        Game.objects.create(title="Unrelated title")

    def test_pagination_preserves_filters_and_shows_the_remaining_games(self):
        url = reverse("gameshelf:game_list")
        filters = {"q": "Orbit", "genre": "action", "tag": "singleplayer"}
        first = self.client.get(url, filters)
        self.assertEqual(len(first.context["games"]), 24)
        self.assertContains(first, 'href="?q=Orbit&amp;genre=action&amp;tag=singleplayer&amp;page=2"')
        second = self.client.get(url, {**filters, "page": 2})
        self.assertEqual([game.title for game in second.context["games"]], ["Orbit 24", "Orbit 25"])
        self.assertNotContains(second, "Unrelated title")

    def test_invalid_page_uses_first_page(self):
        response = self.client.get(reverse("gameshelf:game_list"), {"page": "invalid"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page"].number, 1)
