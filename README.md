# jemiola-labeler

Oznaczanie danych do trenowania modeli YOLO: [Label Studio](https://labelstud.io)
1.23.2 z bazą PostgreSQL w Dockerze, konta dla kilku osób, opcjonalnie HTTPS
przez Caddy. Własny skrypt eksportu do zbioru YOLO z podziałem train/val po
obszarach.

Na start: zwykłe zdjęcia (JPG/PNG) i obrysy kęp (wielokąty), z których eksport
robi zbiór YOLO-seg albo zwykłe ramki. Obrysowywanie przyspiesza opcjonalny
model SAM: klik w kępę daje gotowy obrys. Docelowo dojdą dane wielospektralne
i LiDAR (patrz „Inne formaty danych” na końcu).

## Wymagania

- Docker z Compose v2 (Linux: Docker Engine, Windows: Docker Desktop z WSL 2),
- Python 3.9+ tylko do skryptu eksportu (bez dodatkowych pakietów),
- około 0,5 GB na obrazy Dockera i ~300 MB RAM w spoczynku,
- opcjonalnie dla SAM: kilka GB na obraz Dockera (wymiary w „Wspomaganie SAM”),
  na GPU karta NVIDIA ze sterownikiem obsługującym CUDA 13.2.

## Uruchomienie

1. Skopiuj `.env.example` do `.env` i ustaw e-mail i hasło administratora
   oraz hasło bazy.
2. Uruchom:

   | Linux | Windows |
   |---|---|
   | `scripts/start.sh` | `scripts\start.bat` |
   | `scripts/start.sh sam-gpu` (z SAM na karcie) | `scripts\start.bat sam-gpu` |
   | `scripts/stop.sh` | `scripts\stop.bat` |

   Argumenty: `public` (Caddy z HTTPS), `sam` (SAM na CPU), `sam-gpu`.
   Można je łączyć, np. `start.sh public sam`.

3. Otwórz http://localhost:8080 i zaloguj się kontem z `.env`.

Konto administratora powstaje przy pierwszym starcie. Dane (baza, oznaczenia,
wgrane pliki) leżą w wolumenach Dockera `jemiola-labeler_pgdata` i
`jemiola-labeler_lsdata`. `stop` ich nie usuwa. Kontenery mają
`restart: unless-stopped`, więc po restarcie komputera wstają same, o ile nie
zostały zatrzymane skryptem `stop`.

## Użytkownicy

Rejestracja bez zaproszenia jest wyłączona. Nowe osoby dodajesz przez
**Organization → Invite people**: link zaproszenia wysyłasz samodzielnie
(np. mailem).

## Projekt do oznaczania

1. **Create Project**, nazwa, potem **Labeling Setup → Custom template → Code**
   i wklej [config/labeling/jemiola-polygon.xml](config/labeling/jemiola-polygon.xml)
   (obrysy). [yolo-bbox.xml](config/labeling/yolo-bbox.xml) to wariant
   zapasowy z samymi ramkami. Kolejność etykiet to indeksy klas YOLO (0, 1, …).
   Po rozpoczęciu oznaczania nowe klasy dopisuj tylko na końcu, a w konfiguracji
   z obrysami także w narzędziach SAM (te same nazwy).
2. Obrazy: dwie drogi.
   - **Katalog `files/` (zalecane przy większej liczbie zdjęć).** Wrzuć zdjęcia
     do `files/<obszar>/`, np. `files/aoi1/`, `files/aoi2/`. W projekcie:
     **Settings → Cloud Storage → Add Source Storage → Local files**, ścieżka
     `/label-studio/files/aoi1`, włącz *Treat every bucket object as a source
     file*, zapisz i kliknij **Sync**. Jeden storage na obszar. Katalog
     `files/` jest podpięty tylko do odczytu, a obrazy nie są kopiowane do bazy.
   - **Import w przeglądarce.** Działa, ale pliki trafiają do wolumenu Label
     Studio i nie mają przypisanego obszaru (wszystkie idą do `train`).
3. Oznaczanie: jeden obrys na jedną kępę (klawisz `1` = `jemiola`,
   `2` = `jemiola_martwa`, potem klikanie wierzchołków). Zasady są też w
   nagłówku nad zdjęciem. Obraz bez obiektów zatwierdź bez obrysów: to
   przykład tła, którego model też potrzebuje. **Skip** wyklucza obraz ze
   zbioru.
4. Wątpliwości: przy zaznaczonym obrysie można wybrać **niepewne**, a dla
   całego zdjęcia **do konsultacji**. Eksport podaje ich liczbę i numery zadań,
   a `--skip-flagged` pomija zdjęcia do konsultacji.

### Dlaczego obrysy, a nie ramki

Z obrysów da się policzyć zarówno liczbę kęp, jak i ich powierzchnię (udział
jemioły w koronie, w pikselu zdjęcia lotniczego czy satelitarnego). Ramka
zawyża powierzchnię nieregularnej kępy, a nakładające się ramki liczą ten sam
obszar dwa razy. Ramki eksport robi z obrysów automatycznie (`--task det`),
więc jedno oznaczanie wystarcza do obu wariantów modelu.

## Wspomaganie SAM

SAM (Segment Anything, wersja z pakietu Ultralytics) robi obrys z jednego
kliknięcia albo ramki. Działa jako osobny kontener (`sam/`), uruchamiany
tylko na życzenie:

1. `scripts/start.sh sam-gpu` (karta NVIDIA) albo `scripts/start.sh sam` (CPU).
   Pierwszy start buduje obraz i pobiera wagi modelu do wolumenu
   `jemiola-labeler_samweights`.
2. W projekcie: **Settings → Model → Connect Model**, URL `http://sam:9090`,
   włącz **Interactive preannotations**, zapisz.
3. Przy oznaczaniu włącz **Auto-Annotation** (przełącznik nad zdjęciem),
   wybierz narzędzie SAM (punkt albo ramka) i etykietę, kliknij w kępę.
   Alt+klik dodaje punkt „to nie jest kępa”. Obrys pojawia się jako zwykły
   wielokąt: popraw wierzchołki i zatwierdź. Punkty i ramki SAM nie trafiają
   do eksportu.

Modele (`SAM_MODEL` w `.env`): domyślnie `sam2.1_t.pt` na CPU i
`sam2.1_b.pt` na GPU. `SAM_SIMPLIFY_PX` steruje liczbą wierzchołków obrysu.

Pomiary z 09.12.2026 na sztucznym zdjęciu z kępą (czas odpowiedzi Label
Studio na kliknięcie, z odczytem pliku):

| Wariant | Obraz Dockera | RAM | Pierwszy klik na zdjęciu (1600×1200 / 20 Mpx) | Kolejne kliki |
|---|---|---|---|---|
| GPU, RTX 4080, `sam2.1_b` | 10,1 GB | ~1,1 GiB + ~1,2 GiB VRAM | ~0,15 s / 0,17 s | ~0,15–0,2 s |
| CPU, 32 rdzenie, `sam2.1_t` | 2,6 GB | ~0,9 GiB | ~0,5 s / 0,6 s | ~0,1–0,25 s |
| CPU ograniczony do 2 rdzeni, `sam2.1_t` | 2,6 GB | ~0,9 GiB | ~3 s / 2,8 s | ~0,4 s |

Pierwszy klik na nowym zdjęciu liczy cechy całego obrazu, kolejne na tym
samym zdjęciu korzystają z nich. Na serwerze z 1–2 GB RAM SAM się nie
zmieści: potrzeba ~1 GB więcej niż samo Label Studio.

**Bezpieczeństwo:** w trybie SAM Label Studio ma wyłączoną blokadę adresów
lokalnych dla modeli (`ML_BLOCK_LOCAL_IP=false`), bo kontener `sam` ma adres
w sieci Dockera. Każdy, kto może edytować ustawienia projektu, może wtedy
wskazać jako model dowolny adres w sieci serwera. Lokalnie to bez znaczenia,
ale na publicznym serwerze dawaj uprawnienia tylko zaufanym osobom albo
uruchamiaj SAM tylko na własnym komputerze. `start` bez `sam` usuwa kontener
SAM i przywraca blokadę.

**Licencja:** Ultralytics jest na licencji AGPL-3.0. Do ustalenia, zanim
narzędzie albo modele trafią poza nasz zespół.

## Eksport do YOLO

Wbudowany eksport YOLO w Label Studio 1.23 przy tej konfiguracji gubi nazwy
plików i nie kopiuje obrazów z `files/`. Dlatego służy do tego
[scripts/export_yolo.py](scripts/export_yolo.py):

```
# token: Account & Settings -> Personal Access Token -> Create
export LS_TOKEN=...            # Windows (cmd): set LS_TOKEN=...
python3 scripts/export_yolo.py --project 1 --val aoi2
```

`--project` to numer z adresu `/projects/<numer>`. Wynik trafia do
`export/projekt-<numer>-seg/` (albo `-det` z `--task det`):

```
images/{train,val}/  labels/{train,val}/  classes.txt  data.yaml
```

`data.yaml` można od razu podać do treningu Ultralytics (`data=...`).

- **Format (`--task`):** `seg` (domyślny przy obrysach) zapisuje wielokąty
  w formacie YOLO-seg, a ramki zamienia na czworokąty. `det` zapisuje ramki,
  z obrysów bierze ramkę otaczającą.

- **Podział train/val** idzie po obszarach (pierwszy katalog w `files/`), nie
  po pojedynczych zdjęciach. Zdjęcia z jednego obszaru są do siebie podobne,
  więc losowy podział zawyżyłby wynik walidacji.
- **Nazwy plików** mają prefiks obszaru (`aoi1__DJI_0042.jpg`), więc zdjęcia
  o tej samej nazwie z różnych obszarów się nie nadpiszą.
- **Kilka oznaczeń jednego zdjęcia:** brane jest najnowsze nieanulowane.
- **Bez dostępu do API:** `--json eksport.json` czyta plik z *Export → JSON*.
  Działa tylko dla obrazów z `files/`.

## Pomiar zużycia

```
scripts/measure.sh [czas_s=300] [co_ile_s=5] [etykieta]      # Linux
scripts\measure.bat [czas_s=300] [co_ile_s=5] [etykieta]     # Windows
```

Zapisuje próbki CPU i RAM kontenerów do `measurements/<data>_<etykieta>.csv`
oraz podsumowanie (średnia i maksimum na kontener, RAM łącznie, rozmiary obrazów
i wolumenów) do `.txt`. Warto zmierzyć bezczynność i realną sesję oznaczania,
np. `measure.sh 1800 10 oznaczanie-3-osoby`.

Pomiary z 09.12.2026 (Linux, 32 rdzenie, pusta baza):

| Scenariusz | Label Studio CPU / RAM | Postgres CPU / RAM | RAM razem |
|---|---|---|---|
| Bezczynność, 60 s | ~0% / 255 MiB | ~0,4% / 44 MiB | ~300 MiB |
| 2 pętle bez przerw, ~24 zapytania/s, 60 s | ~140% / 271 MiB | ~42% / 52 MiB | ~323 MiB |

Drugi scenariusz to obciążenie syntetyczne, znacznie większe niż kilka osób
oznaczających ręcznie (zapytanie co kilka sekund na osobę). RAM jest prawie
stały, a CPU skaluje się z liczbą zapytań. Wstępny wniosek: serwer z 1 vCPU
i 1 GB RAM powinien wystarczyć dla kilku osób, a 2 GB daje zapas na eksporty
i aktualizacje. Do potwierdzenia pomiarem prawdziwej sesji.

Obrazy Dockera zajmują ok. 361 MiB (Label Studio) i 113 MiB (Postgres).
Miejsce na dysku rośnie głównie ze zdjęciami w `files/`.

## Wdrożenie na serwer (VPS)

Założenia: VPS z Ubuntu/Debianem i dostępem SSH, domena albo subdomena,
której DNS ustawiasz sam (np. w panelu MyDevil). Bez SAM: wystarczy 1 vCPU
i 1–2 GB RAM (pomiary wyżej), z kilkoma GB dysku plus miejsce na zdjęcia.

### 1. DNS

W panelu domeny dodaj rekord **A** dla subdomeny (np.
`jemiola.twoja-domena.pl`) wskazujący na adres IPv4 serwera. Jeśli serwer ma
IPv6, także rekord **AAAA**. Sprawdzenie: `dig +short jemiola.twoja-domena.pl`
ma zwrócić IP serwera, zanim uruchomisz Caddy (inaczej certyfikat się nie
wystawi, a Let's Encrypt po kilku nieudanych próbach blokuje na godzinę).

### 2. Serwer: Docker i zapora

```
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER        # potem wyloguj się i zaloguj ponownie
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable
```

Uwaga: porty publikowane przez Dockera omijają reguły `ufw`. Tutaj publiczne
są tylko 80 i 443 (Caddy), a Label Studio słucha na 127.0.0.1, więc to nie
szkodzi.

### 3. Kod

Repozytorium jest prywatne, więc serwer potrzebuje klucza tylko do odczytu
(deploy key):

```
ssh-keygen -t ed25519 -N "" -f ~/.ssh/jemiola_deploy -C jemiola-deploy
cat ~/.ssh/jemiola_deploy.pub
# GitHub: repo -> Settings -> Deploy keys -> Add deploy key (bez "Allow write access")
cat >> ~/.ssh/config <<'CFG'
Host github-jemiola
  HostName github.com
  IdentityFile ~/.ssh/jemiola_deploy
CFG
git clone git@github-jemiola:<konto>/jemiola-labeler.git && cd jemiola-labeler
```

### 4. Konfiguracja

```
cp .env.example .env && chmod 600 .env
sed -i "s/^LABEL_STUDIO_ADMIN_PASSWORD=.*/LABEL_STUDIO_ADMIN_PASSWORD=$(openssl rand -hex 16)/" .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
nano .env
```

W `.env` ustaw:
- `LABEL_STUDIO_ADMIN_EMAIL`: prawdziwy adres (to login administratora),
- `LABEL_STUDIO_HOST=https://jemiola.twoja-domena.pl`,
- `DOMAIN=jemiola.twoja-domena.pl`.

Hasło administratora odczytasz z `.env` i zmienisz po pierwszym logowaniu.
Konto administratora powstaje przy pierwszym starcie. Nie sprawdzałem, czy
późniejsza zmiana e-maila lub hasła w `.env` zmienia istniejące konto, więc
hasło zmieniaj w interfejsie (Account & Settings).

### 5. Start

```
scripts/start.sh public
docker compose --profile public logs caddy | grep -i certificate
```

Otwórz `https://jemiola.twoja-domena.pl`, zaloguj się, załóż projekt
z [jemiola-polygon.xml](config/labeling/jemiola-polygon.xml) i zaproś osoby
(**Organization → Invite people**).

### 6. Zdjęcia

Duże zbiory wysyłaj do `files/<obszar>/` przez `rsync` zamiast importu
w przeglądarce (wznawianie po zerwaniu, bez limitu rozmiaru wysyłki):

```
rsync -avP --chmod=D755,F644 ./zdjecia/aoi1/ uzytkownik@serwer:jemiola-labeler/files/aoi1/
```

Potem w projekcie **Local files** ze ścieżką `/label-studio/files/aoi1`
i **Sync** (patrz „Projekt do oznaczania”). Pliki muszą być czytelne dla
wszystkich (`F644`), bo kontener Label Studio działa jako inny użytkownik.

### 7. Kopia zapasowa i aktualizacje

```
crontab -e
0 3 * * * /home/<uzytkownik>/jemiola-labeler/scripts/backup.sh >> /home/<uzytkownik>/jemiola-labeler/backups/backup.log 2>&1
```

[scripts/backup.sh](scripts/backup.sh) zapisuje do `backups/` zrzut bazy
i archiwum wolumenu Label Studio (wgrane pliki, klucz `SECRET_KEY`) i zostawia
14 ostatnich kopii. Kopie leżą na tym samym serwerze, więc co jakiś czas
ściągnij je do siebie (`rsync -avP serwer:jemiola-labeler/backups/ ...`).
Zdjęcia z `files/` masz u siebie jako oryginały.

Aktualizacja kodu: `git pull && scripts/start.sh public`. Przed zmianą
`LABEL_STUDIO_VERSION` zrób kopię: nowa wersja Label Studio migruje bazę
przy starcie i nie da się tego cofnąć bez kopii.

### Odtworzenie z kopii

```
scripts/stop.sh
docker volume rm jemiola-labeler_pgdata jemiola-labeler_lsdata
docker compose up -d db && sleep 10
gunzip -c backups/<data>_db.sql.gz | docker compose exec -T db psql -U labelstudio labelstudio
docker run --rm -i -v jemiola-labeler_lsdata:/data alpine:3 tar xzf - -C /data < backups/<data>_lsdata.tar.gz
scripts/start.sh public
```

Odtwarzanie nie było jeszcze sprawdzane.

## Inne formaty danych (plan)

Label Studio wyświetla obrazy, które otwiera przeglądarka (JPG, PNG, WebP).
Dlatego:

- **Ortofotomapy GeoTIFF:** trzeba je pociąć na kafelki 640×640 z zapisem
  georeferencji kafelka, żeby ramki dało się potem przeliczyć na współrzędne.
- **Dane wielospektralne:** trzeba złożyć 3 wybrane pasma w kompozyt
  (np. RedEdge/NIR/Red) do podglądu. Ramki są wspólne dla wszystkich pasm,
  a eksport może wtedy wskazywać pełny wielokanałowy plik.
- **LiDAR:** Label Studio nie oznacza chmur punktów. Da się oznaczać rastry
  pochodne (model wysokości koron, intensywność) jako obrazy. Do oznaczania
  bezpośrednio w 3D potrzebne byłoby osobne narzędzie.

## Status sprawdzenia

| Element | Linux | Windows |
|---|---|---|
| `docker-compose.yml` | uruchomiony i sprawdzony 09.12.2026 | nieuruchamiany |
| `start`, `stop` | `.sh` uruchomione, także z `sam` i `sam-gpu` | `.bat` nieuruchamiane |
| SAM (`compose.sam*.yml`, `sam/`) | CPU i GPU: połączenie z Label Studio, obrys z punktu, ramki, punktu negatywnego | nieuruchamiany |
| `measure` | `.sh` uruchomiony | `.bat` + `.ps1` nieuruchamiane |
| `export_yolo.py` | uruchomiony: obrazy z `files/`, import w przeglądarce, tryb `--json`; obrysy `seg` i `det` (sprawdzone walidatorem etykiet Ultralytics) | nieuruchamiany |
| Profil `public` (Caddy) | nieuruchamiany | nieuruchamiany |
| `backup.sh` | uruchomiony (zrzut bazy + archiwum wolumenu); odtwarzanie niesprawdzone | brak wersji `.bat` |

Na Linuksie sprawdzone zostały też:
- logowanie,
- blokada rejestracji bez zaproszenia,
- oznaczanie przez API,
- konfiguracja `jemiola-polygon.xml` (przyjęta przez Label Studio przy
  tworzeniu projektu; wygląd w przeglądarce, w tym narzędzia SAM i przełącznik
  Auto-Annotation, nie był oglądany),
- tło i podział po obszarach w eksporcie.
# jemiola-labeler
