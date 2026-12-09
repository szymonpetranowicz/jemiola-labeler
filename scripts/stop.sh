#!/usr/bin/env bash
# Zatrzymuje kontenery (takze Caddy i SAM). Dane (baza, oznaczenia, wagi SAM)
# zostaja w wolumenach Dockera.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f docker-compose.yml -f compose.sam.yml --profile public down
