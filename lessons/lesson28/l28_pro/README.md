# GameShelf 1.0.0

Katalog gier z rejestracją i prywatną biblioteką użytkownika. Gra może należeć
do posiadanych albo wishlisty. W bibliotece można edytować status rozgrywki,
opcjonalną ocenę 1–10 i prywatną notatkę oraz usunąć wpis po potwierdzeniu.
Usunięcie wpisu nie usuwa gry z katalogu.
Gry obsługują okładki przesyłane przez admina; przy braku obrazu lub pliku
wyświetlany jest domyślny placeholder.

## Uruchamianie

Korzystaj ze wspólnego `.venv` kursu. Polecenia `manage.py` wykonuj z tego folderu.
Konfiguracja PostgreSQL i Django jest pobierana z lokalnego `../.env`.

```powershell
python manage.py migrate
python manage.py runserver
```

Katalog: `/games/`, biblioteka: `/library/`, panel administratora: `/admin/`.
Dokumentacja API: `/api/schema/swagger-ui/` (Swagger UI) i `/api/schema/redoc/` (ReDoc).
Katalog HTML pokazuje po 24 gry i zachowuje filtry podczas zmiany strony.

Przy konfiguracji od zera utwórz bazę PostgreSQL i ustaw własne wartości w
lokalnym `../.env`: `DJANGO_SECRET_KEY`, `POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, `POSTGRES_HOST` i `POSTGRES_PORT`. Do pracy lokalnej
ustaw `DJANGO_DEBUG=True`, aby serwer deweloperski obsługiwał pliki statyczne
i okładki. Konto admina utworzysz przez `python manage.py createsuperuser`.

## Seeder

```powershell
# Domyślnie 100 fikcyjnych gier, bez tworzenia użytkowników.
python manage.py seed_db

# 3 użytkowników, po 10 gier w każdej bibliotece.
python manage.py seed_db --games 100 --users 3 --entries-per-user 10 --seed 28
```

- Każda gra ma gatunek i tag FAKE oraz dodatkowy fikcyjny gatunek/tag.
- Polecenie wykorzystuje istniejące identyfikatory `Game.seed_key` i dodaje
  brakujące rekordy. Ponowne uruchomienie nie nadpisuje tytułów, ocen, notatek
  ani haseł. Mniejsze wartości opcji nie usuwają wcześniejszych danych.
- Użytkownicy mają nazwy `gameshelf_fake_001`, `gameshelf_fake_002` itd.
  Grupa `GameShelf seeded users` oznacza konta seedera i nie nadaje uprawnień.
  Kolizja z ręcznie utworzonym kontem przerywa polecenie i wycofuje jego zmiany.
- `--entries-per-user` wymaga `--users` i nie może przekraczać `--games`.
  Wpisy obejmują posiadane gry i wishlistę, przykładowe statusy, oceny i notatki.

Domyślnie nowe konta testowe mają nieużywalne hasło. Aby umożliwić im logowanie,
przed pierwszym utworzeniem ustaw własne silne hasło w zmiennej środowiskowej
`GAMESHELF_SEED_PASSWORD` (lub lokalnym, ignorowanym przez Git pliku `../.env`):

```powershell
python manage.py seed_db --users 3 --entries-per-user 10 --user-password-env GAMESHELF_SEED_PASSWORD
```

Seeder odczyta hasło ze zmiennej i zastosuje je wyłącznie do **nowych** kont.
Nie wypisuje hasła. Hasło istniejącego konta można zmienić w panelu admina.

## Import RAWG

Ustaw `RAWG_API_KEY` w środowisku lub w lokalnym `../.env`. Następnie:

```powershell
python manage.py import_games --genre action --limit 10
```

Import pobiera jedną partię gier PC (limit 1–20), zapisuje okładki lokalnie
i rozpoznaje powtórzenia po ID RAWG. Ponowny import zachowuje ręczne edycje.
Jeśli pobranie obrazu się nie uda, gra korzysta z placeholdera. Źródło:
[dokumentacja RAWG](https://api.rawg.io/docs/).

## API, OpenAPI i Swagger UI

- Katalog publiczny: `/api/v1/games/`, `/api/v1/games/{id}/`, `/api/v1/genres/`, `/api/v1/tags/`.
- Biblioteka: `GET/POST /api/v1/library/` i `GET/PATCH/DELETE /api/v1/library/{id}/`.
- Schemat: `/api/schema/`; interfejsy: `/api/schema/swagger-ui/` i `/api/schema/redoc/`.

Przykład w Swagger UI:

1. Wybierz **Sign in to test your library** i zaloguj się na konto testowe.
2. W **List games → Try it out** ustaw `genre=fake` i `tag=fake`. Weź `id` gry,
   której jeszcze nie masz w bibliotece (najpierw uruchom `seed_db`, jeśli katalog jest pusty).
3. W **Save a game** wyślij JSON `{"game": 1, "list_type": "wishlist"}`,
   podmieniając `1` na ID gry. Odpowiedź **201** zawiera osobne `id` wpisu.
4. W **Update my saved game** użyj ID **wpisu** i wyślij `{"list_type": "owned"}`
   (**200**). Spróbuj `{"rating": 11}` (**400**).
5. W **Remove my saved game** usuń utworzony wpis testowy (**204**).

Swagger działa pod tym samym adresem co Django: przeglądarka wysyła ciasteczko
sesji, a Swagger dołącza `X-CSRFToken` do zapisów. Przy ręcznych żądaniach
wyślij sesję, ciasteczko CSRF i nagłówek z tokenem. Bez sesji lub poprawnego
CSRF zapis zwróci **403**; cudzy wpis zwróci **404**. Ponowny POST tej samej
gry zwróci **400**. Posiadanej gry nie można przenieść na wishlistę.

Schemat można zweryfikować poleceniem `python manage.py spectacular --validate --fail-on-warn`.
Dokumentacja: [DRF SessionAuthentication](https://www.django-rest-framework.org/api-guide/authentication/#sessionauthentication)
i [drf-spectacular](https://drf-spectacular.readthedocs.io/en/latest/readme.html).

## Panel admina

Listy wspierają wyszukiwanie, filtrowanie i sortowanie. Gry pokazują liczbę
użytkowników, którzy je zapisali; studia, gatunki i tagi pokazują liczbę gier.
Przy grze można edytować powiązane wpisy bibliotek. Prywatne notatki nie trafiają
do publicznego katalogu; uprawniony administrator ma dostęp do nich w formularzu wpisu.

## Sprawdzanie

```powershell
python manage.py test GameShelf
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py spectacular --validate --fail-on-warn
```

Testy obejmują modele, rejestrację i sesje, filtrowanie, podpowiedzi, oba rodzaje
list, unikalność, prywatność, edycję, usuwanie, admina, seeder i okładki. Testy
całych przepływów używają `Client(enforce_csrf_checks=True)`. Uploady testowe
trafiają do katalogów tymczasowych, a test serwowania mediów odczytuje prawdziwy PNG.

## Okładki i media

Pole `Game.cover` to `ImageField`. W adminie wybierz plik obrazu i zapisz grę.
Plik trafia do `media/covers/`; w bazie znajduje się jego względna ścieżka.
`media/` jest ignorowane przez Git. Kopia bazy nie zastępuje kopii samych obrazów.
Przy lokalnym `DEBUG=True` Django udostępnia pliki pod `/media/`; konfiguracja
produkcyjnego serwowania mediów będzie osobnym elementem wdrożenia.

`Game.cover_url` zwraca URL istniejącego pliku lub statycznego SVG, gdy okładki
nie ma albo plik zniknął ze storage. Korzystają z niego katalog, szczegóły i biblioteka.

## Dokumentacja PL aktualizowana z kodu

W folderze lekcji znajdują się: `taskPL.md`, `roadmapPL.md`, `lesson-28-DONE.md`
i `most_interesting.md`. Generator bierze statusy z `roadmap_done.md`, polskie
opisy z `docs_pl_data.py`, a bloki kodu i numery linii bezpośrednio ze źródeł.

Z głównego folderu kursu:

```powershell
python lessons/lesson28/update_docs.py
python lessons/lesson28/update_docs.py --check
```

Helper `python runserver.py` odświeża te cztery pliki przy każdym uruchomieniu.
Instrukcje `../AGENTS.md` wymagają odświeżenia ich przy następnych zmianach;
test dokumentacji wykrywa nieaktualne pliki. Zwykłe `manage.py runserver` nie
uruchamia generatora. Opis nowego etapu lub nowego ciekawego bloku dopisz
do `docs_pl_data.py`; nie poprawiaj ręcznie wygenerowanych kopii kodu.

Warto prześledzić `UserGameEditForm` (lista dozwolonych pól), widoki biblioteki
(`user=request.user`), ograniczenia bazy w `UserGame.Meta` i różnicę między
`get_or_create` a `update_or_create`. Dokumentacja etapów: `../roadmap_done.md`.

## Import Steam bez klucza API

Z folderu `l28_pro`, z aktywnym środowiskiem kursu:

```powershell
python manage.py migrate
python manage.py import_steam --limit 5
python manage.py import_steam --limit 1000
```

Lista pochodzi z pierwszej strony SteamSpy (`request=all&page=0`), uporządkowanej
według szacowanej liczby właścicieli, a nie aktualnej liczby graczy. Szczegóły
pobierane są z publicznego interfejsu sklepu Steam `api/appdetails`, bez klucza.
Limit oznacza liczbę sprawdzanych pozycji (1–1000), więc po pominięciu DLC lub
niedostępnych gier wynik może być mniejszy niż 1000. Dane SteamSpy są szacunkowe.

Importer pobiera angielskie opisy, datę premiery (niepewne daty pozostają puste),
pierwsze studio deweloperskie oraz gatunki. Tagi pobiera osobne polecenie opisane poniżej. Importer nie pobiera cen.
Obrazki ładuje przeglądarka z `external_cover_url`; importer nie zapisuje plików.
Ręcznie przesłana okładka ma pierwszeństwo przed zewnętrznym linkiem.
Katalog, biblioteka i szczegóły pokazują całe obrazki w poziomej ramce 460:215
(`object-fit: contain`); inne proporcje mają wolne miejsce zamiast przycięcia.
Brak URL oznacza placeholder; niedziałający zdalny URL może dać niedostępny obraz.

Domyślna przerwa pomiędzy zapytaniami Steam to 1,5 sekundy (`--delay`, 1,5–60).
Pełny pierwszy import zajmuje co najmniej około 25 minut plus czas odpowiedzi.
Błędy tymczasowe są ponawiane maksymalnie trzy razy. Po wyczerpaniu prób import
zatrzymuje się, zachowując ukończone gry. Ponowne uruchomienie pomija istniejące
`steam_app_id`, także po ręcznych edycjach. Nie aktualizuje istniejących danych.
Nie uruchamiaj wielu importerów naraz; przed ponownym pobraniem listy SteamSpy
odczekaj co najmniej minutę.

Gry RAWG i ręczne wpisy nie są automatycznie łączone po tytule: tytuł nie jest
pewnym identyfikatorem. Można przypisać prawidłowe `steam_app_id` w adminie przed
importem, aby uniknąć oddzielnego rekordu tej samej gry.

Dla nauki: prześledź `fetch_json` (HTTP i retry), `save_game` (transakcja jednej
gry i `get_or_create`) oraz `Game.cover_url` (wybór źródła obrazka).

## Uzupełnianie tagów SteamSpy

```powershell
python manage.py migrate
python manage.py import_steam_tags
```

Polecenie dla każdej istniejącej gry ze `steam_app_id` pobiera 10 różnych tagów
z największą liczbą głosów. Przy mniejszej liczbie tagów zapisuje dostępne.
Nie wymaga klucza API. Nazwy pozostają w języku źródła.
`--limit 5` umożliwia małą próbę; `--delay 1.1` określa przerwę (minimum 1 s).

Tagi są dodawane przez `game.tags.add()`, więc ręczne powiązania pozostają.
Gra może mieć łącznie więcej niż 10 tagów, jeśli miała już własne tagi.
Nazwy porównywane są bez rozróżniania wielkości liter; kolizje slugów mają
osobny przyrostek, aby różne nazwy nie zostały połączone przypadkowo.

`steam_tags_imported_at` zapisuje zakończenie importu każdej gry razem z tagami
w jednej transakcji. Ponowne uruchomienie pomija zakończone gry, również te,
dla których źródło zwróciło pustą listę. Niepoprawne odpowiedzi pozostają do
ponowienia. Błąd sieci po wyczerpaniu prób zatrzymuje proces bez cofania
ukończonych gier. `--refresh` ponawia pobieranie, dopisując aktualne tagi;
nie usuwa wcześniejszych ani ręcznych tagów.

Filtr katalogu oraz `/api/v1/games/?tag=puzzle` korzystają ze wspólnej relacji
`Game.tags`. Warto prześledzić `top_tags` (sortowanie po liczbie głosów) oraz
`save_tags` (relacja wiele-do-wielu i transakcja).
