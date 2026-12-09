@echo off
rem Zatrzymuje kontenery (takze Caddy i SAM). Dane (baza, oznaczenia, wagi SAM)
rem zostaja w wolumenach Dockera.
cd /d "%~dp0.."
docker compose -f docker-compose.yml -f compose.sam.yml --profile public down
