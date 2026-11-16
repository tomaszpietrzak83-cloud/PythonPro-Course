"""Import SteamSpy's most-owned games, enriched with Steam Store details."""

import json
import time
from datetime import datetime
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.html import strip_tags
from django.utils.text import slugify

from GameShelf.models import Game, Genre, Studio

STEAMSPY_URL = "https://steamspy.com/api.php"
STORE_URL = "https://store.steampowered.com/api/appdetails"


def fetch_json(url, **params):
    """Use the OS certificate store; retry temporary failures, never disable TLS."""
    request = Request(
        f"{url}?{urlencode(params)}", headers={"User-Agent": "GameShelf/1.0"}
    )
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.load(response)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            return data
        except HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise CommandError(
                    f"Source returned HTTP {error.code}."
                ) from None
            if attempt == 2:
                raise CommandError(
                    "Source is busy; rerun later to resume."
                ) from None
            try:
                delay = float(error.headers.get("Retry-After", "60"))
            except (ValueError, TypeError):
                delay = 60
            time.sleep(min(120, max(5, delay)))
        except (URLError, TimeoutError, OSError, ValueError) as error:
            if attempt == 2:
                raise CommandError(
                    "Cannot read source JSON. Check connection/certificates and retry."
                ) from error
            time.sleep(2 ** (attempt + 1))


def image_url(value):
    if not isinstance(value, str) or len(value) > 1000:
        return ""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        allowed = any(
            host == domain or host.endswith("." + domain)
            for domain in (
                "steamstatic.com",
                "steamusercontent.com",
                "akamaihd.net",
            )
        )
        return (
            value
            if parsed.scheme == "https" and allowed and not parsed.username
            else ""
        )
    except ValueError:
        return ""


def release_date(value):
    if not isinstance(value, dict) or value.get("coming_soon"):
        return None
    # Details are requested in English so month names and formats are predictable.
    for fmt in ("%d %b, %Y", "%b %d, %Y", "%d %B, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value.get("date", ""), fmt).date()
        except (ValueError, TypeError):
            pass
    return None


@transaction.atomic
def save_game(appid, detail):
    """Commit each complete game separately so an interrupted import can resume."""
    description = (
        detail.get("short_description")
        or detail.get("detailed_description")
        or ""
    )
    game, created = Game.objects.get_or_create(
        steam_app_id=appid,
        defaults={
            "title": detail["name"].strip()[:120],
            "description": unescape(strip_tags(description))
            if isinstance(description, str)
            else "",
            "external_cover_url": image_url(detail.get("header_image")),
            "release_date": release_date(detail.get("release_date")),
        },
    )
    if not created:
        return False
    developers = detail.get("developers")
    if (
        isinstance(developers, list)
        and developers
        and isinstance(developers[0], str)
    ):
        name = developers[0].strip()[:120]
        if name:
            game.studio, _ = Studio.objects.get_or_create(name=name)
            game.save(update_fields=["studio"])
    genres = detail.get("genres")
    for item in genres if isinstance(genres, list) else []:
        name = item.get("description") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name.strip():
            continue
        name = name.strip()[:80]
        slug = slugify(name)[:80]
        if slug:
            genre = Genre.objects.filter(name=name).first()
            if genre is None:
                genre, _ = Genre.objects.get_or_create(
                    slug=slug, defaults={"name": name}
                )
            game.genres.add(genre)
    return True


class Command(BaseCommand):
    help = "Import up to 1000 popular Steam games without an API key (external images)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=1000)
        parser.add_argument("--delay", type=float, default=1.5)

    def handle(self, *args, **options):
        limit, delay = options["limit"], options["delay"]
        if not 1 <= limit <= 1000:
            raise CommandError("--limit must be between 1 and 1000.")
        if not 1.5 <= delay <= 60:
            raise CommandError("--delay must be between 1.5 and 60 seconds.")
        self.stdout.write(
            "Reading SteamSpy top page by estimated owners (not live player ranking)..."
        )
        listing = fetch_json(STEAMSPY_URL, request="all", page=0)
        candidates = []
        seen = set()
        for item in listing.values():
            appid = item.get("appid") if isinstance(item, dict) else None
            if type(appid) is int and 0 < appid < 2**63 and appid not in seen:
                candidates.append(appid)
                seen.add(appid)
        if not candidates:
            raise CommandError("SteamSpy returned no valid game IDs.")
        created = reused = skipped = 0
        requested = False
        for index, appid in enumerate(candidates[:limit], start=1):
            if Game.objects.filter(steam_app_id=appid).exists():
                reused += 1
                continue
            if requested:
                time.sleep(delay)
            requested = True
            # Exhausted network retries stop the run; earlier games remain saved.
            payload = fetch_json(STORE_URL, appids=appid, l="english", cc="pl")
            result = payload.get(str(appid))
            detail = (
                result.get("data")
                if isinstance(result, dict) and result.get("success") is True
                else None
            )
            if (
                not isinstance(detail, dict)
                or detail.get("type") != "game"
                or detail.get("steam_appid") != appid
                or not isinstance(detail.get("name"), str)
                or not detail["name"].strip()
            ):
                skipped += 1
                self.stderr.write(
                    f"Steam {appid}: unavailable or not a game; skipped."
                )
                continue
            is_new = save_game(appid, detail)
            created += int(is_new)
            reused += int(not is_new)
            self.stdout.write(
                f"[{index}/{min(limit, len(candidates))}] Steam {appid}: saved."
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created}; reused {reused}; skipped {skipped}. "
                "Images use external URLs; no image files downloaded."
            )
        )
