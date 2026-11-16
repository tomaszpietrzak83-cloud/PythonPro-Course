"""Enrich existing Steam games with their ten most-voted SteamSpy tags."""

import hashlib
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from GameShelf.models import Game, Tag

from .import_steam import STEAMSPY_URL, fetch_json


def top_tags(payload, appid):
    if payload.get("appid") != appid:
        raise ValueError("SteamSpy returned a different app ID")
    tags = payload.get("tags")
    if tags == []:
        return []
    if not isinstance(tags, dict):
        raise ValueError("Missing or invalid tags")
    ranked = sorted(
        (
            (name.strip(), votes)
            for name, votes in tags.items()
            if isinstance(name, str)
            and 0 < len(name.strip()) <= 80
            and type(votes) is int
            and votes > 0
        ),
        key=lambda item: (-item[1], item[0].casefold()),
    )
    if tags and not ranked:
        raise ValueError("No valid tag votes")
    names, seen = [], set()
    for name, _ in ranked:
        if name.casefold() not in seen:
            names.append(name)
            seen.add(name.casefold())
        if len(names) == 10:
            break
    return names


def get_tag(name):
    existing = Tag.objects.filter(name__iexact=name).order_by("pk").first()
    if existing:
        return existing
    base = slugify(name)[:60] or "tag"
    slug = base
    suffix = hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
    attempt = 0
    while Tag.objects.filter(slug=slug).exists():
        attempt += 1
        slug = f"{base}-{suffix}-{attempt}"
    return Tag.objects.get_or_create(name=name, defaults={"slug": slug})[0]


@transaction.atomic
def save_tags(game, names):
    # add() preserves manual tags and does not duplicate existing relations.
    game.tags.add(*(get_tag(name) for name in names))
    game.steam_tags_imported_at = timezone.now()
    game.save(update_fields=["steam_tags_imported_at"])


class Command(BaseCommand):
    help = "Add the top 10 SteamSpy tags to existing Steam games, without an API key."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int)
        parser.add_argument("--delay", type=float, default=1.1)
        parser.add_argument("--refresh", action="store_true")

    def handle(self, *args, **options):
        limit, delay = options["limit"], options["delay"]
        if limit is not None and limit < 1:
            raise CommandError("--limit must be positive.")
        if not 1 <= delay <= 60:
            raise CommandError("--delay must be between 1 and 60 seconds.")
        games = Game.objects.filter(steam_app_id__isnull=False).order_by("pk")
        if not options["refresh"]:
            games = games.filter(steam_tags_imported_at__isnull=True)
        if limit is not None:
            games = games[:limit]
        games = list(games)
        self.stdout.write(f"Steam games pending: {len(games)}.")
        updated = empty = skipped = 0
        for index, game in enumerate(games, start=1):
            if index > 1:
                time.sleep(delay)
            payload = fetch_json(
                STEAMSPY_URL, request="appdetails", appid=game.steam_app_id
            )
            try:
                names = top_tags(payload, game.steam_app_id)
            except ValueError:
                skipped += 1
                self.stderr.write(
                    f"Steam {game.steam_app_id}: invalid tags; retry next run."
                )
                continue
            save_tags(game, names)
            updated += 1
            empty += int(not names)
            self.stdout.write(
                f"[{index}/{len(games)}] Steam {game.steam_app_id}: {len(names)} tags."
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Updated {updated}; without source tags {empty}; skipped {skipped}."
            )
        )
