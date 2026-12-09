#!/usr/bin/env bash
# Pomiar zuzycia zasobow kontenerow narzedzia (CPU, RAM) + rozmiar obrazow i wolumenow.
#
#   scripts/measure.sh [czas_s=300] [co_ile_s=5] [etykieta=pomiar]
#
# Wynik: measurements/<data>_<etykieta>.csv (probki) i .txt (podsumowanie).
# Przyklad: idle przez 10 min, potem to samo w trakcie oznaczania przez 2 osoby:
#   scripts/measure.sh 600 5 idle
#   scripts/measure.sh 600 5 oznaczanie-2-osoby
set -euo pipefail
# Kropka dziesietna niezaleznie od jezyka systemu (pl_PL daje przecinek, ktory psuje CSV).
export LC_ALL=C
cd "$(dirname "$0")/.."

DURATION=${1:-300}
INTERVAL=${2:-5}
LABEL=${3:-pomiar}
PROJECT=jemiola-labeler
STAMP=$(date +%Y%m%d-%H%M%S)
CSV="measurements/${STAMP}_${LABEL}.csv"
TXT="measurements/${STAMP}_${LABEL}.txt"

mapfile -t CONTAINERS < <(docker ps --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Names}}')
if [ ${#CONTAINERS[@]} -eq 0 ]; then
  echo "Zadne kontenery projektu $PROJECT nie dzialaja - uruchom scripts/start.sh" >&2
  exit 1
fi

echo "timestamp,container,cpu_percent,mem_mib,pids" > "$CSV"
echo "Pomiar ${DURATION}s co ${INTERVAL}s: ${CONTAINERS[*]} -> $CSV"

end=$(( $(date +%s) + DURATION ))
while [ "$(date +%s)" -lt "$end" ]; do
  ts=$(date -Iseconds)
  docker stats --no-stream --format '{{.Name}};{{.CPUPerc}};{{.MemUsage}};{{.PIDs}}' "${CONTAINERS[@]}" |
    awk -F';' -v ts="$ts" '
      function mib(s,   n, u) {
        n = s; sub(/[A-Za-z]+$/, "", n); u = s; sub(/^[0-9.]+/, "", u)
        if (u == "B") return n / 1048576
        if (u == "KiB" || u == "kB") return n / 1024
        if (u == "MiB" || u == "MB") return n
        if (u == "GiB" || u == "GB") return n * 1024
        return n
      }
      { cpu = $2; sub(/%/, "", cpu); split($3, m, " / "); printf "%s,%s,%s,%.1f,%s\n", ts, $1, cpu, mib(m[1]), $4 }' >> "$CSV"
  sleep "$INTERVAL"
done

{
  echo "Pomiar: $LABEL, $(date -Iseconds), ${DURATION}s co ${INTERVAL}s"
  echo "Host: $(uname -sr), CPU: $(nproc), RAM: $(awk '/MemTotal/ {printf "%.1f GiB", $2/1048576}' /proc/meminfo)"
  echo
  echo "Kontener                         CPU% sr   CPU% max   RAM MiB sr   RAM MiB max"
  awk -F, 'NR > 1 {
      n[$2]++; c[$2] += $3; m[$2] += $4
      if ($3 > cm[$2]) cm[$2] = $3
      if ($4 > mm[$2]) mm[$2] = $4
      tot[$1] += $4
    }
    END {
      for (k in n) printf "%-32s %8.2f %10.2f %12.1f %13.1f\n", k, c[k]/n[k], cm[k], m[k]/n[k], mm[k]
      for (t in tot) if (tot[t] > peak) peak = tot[t]
      printf "\nRAM razem (najwyzsza probka): %.1f MiB\n", peak
    }' "$CSV"
  echo
  echo "Obrazy:"
  for c in "${CONTAINERS[@]}"; do
    img=$(docker inspect --format '{{.Config.Image}}' "$c")
    size=$(docker image inspect --format '{{.Size}}' "$img")
    awk -v i="$img" -v s="$size" 'BEGIN { printf "  %-40s %.0f MiB\n", i, s/1048576 }'
  done
  echo "Wolumeny:"
  for v in $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT"); do
    printf "  %-40s %s\n" "$v" "$(docker run --rm -v "$v":/v:ro postgres:16-alpine du -sh /v | cut -f1)"
  done
} | tee "$TXT"
