#!/usr/bin/env bash
# Uruchamia Label Studio i czeka, az odpowie.
#
#   scripts/start.sh [public] [sam | sam-gpu]
#
#   public   Caddy z HTTPS (hosting na domenie)
#   sam      model SAM do wspomaganego obrysowywania, na CPU
#   sam-gpu  model SAM na karcie NVIDIA
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "Brak pliku .env - skopiuj .env.example do .env i uzupelnij hasla." >&2
  exit 1
fi

files=(-f docker-compose.yml)
profiles=()
sam=""
for a in "$@"; do
  case "$a" in
    public)  profiles+=(--profile public) ;;
    sam)     sam=cpu ;;
    sam-gpu) sam=gpu ;;
    *) echo "Nieznany argument: $a (dozwolone: public, sam, sam-gpu)" >&2; exit 1 ;;
  esac
done
if [ -n "$sam" ]; then
  files+=(-f compose.sam.yml)
  [ "$sam" = gpu ] && files+=(-f compose.sam-gpu.yml)
fi

# Bez SAM usun ewentualny kontener SAM z poprzedniego uruchomienia
# (inaczej Label Studio zostaloby z wylaczona blokada adresow lokalnych).
docker compose "${files[@]}" "${profiles[@]}" up -d --build --remove-orphans

port=$(grep -E '^LABEL_STUDIO_PORT=' .env | cut -d= -f2 || true)
url="http://127.0.0.1:${port:-8080}/health"
echo "Czekam na Label Studio ($url)..."
ready=""
for _ in $(seq 1 90); do
  if curl -fsS "$url" >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [ -z "$ready" ]; then
  echo "Label Studio nie odpowiedzialo w 3 minuty. Logi: docker compose logs label-studio" >&2
  exit 1
fi

if [ -n "$sam" ]; then
  # Pierwszy start pobiera wagi modelu (do ~200 MB), wiec moze to potrwac.
  echo "Czekam na model SAM..."
  for _ in $(seq 1 150); do
    state=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose "${files[@]}" ps -q sam)" 2>/dev/null || true)
    [ "$state" = healthy ] && break
    sleep 2
  done
  if [ "$state" != healthy ]; then
    echo "SAM nie wstal w 5 minut. Logi: docker compose -f docker-compose.yml -f compose.sam.yml logs sam" >&2
    exit 1
  fi
  echo "SAM gotowy: w projekcie Settings -> Model -> Connect Model, URL http://sam:9090"
fi

host=$(grep -E '^LABEL_STUDIO_HOST=' .env | cut -d= -f2 || true)
echo "Gotowe: ${host:-http://localhost:8080}"
