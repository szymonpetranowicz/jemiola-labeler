#!/usr/bin/env bash
# Kopia zapasowa: baza (pg_dump) + pliki wgrane przez przegladarke i klucze
# Label Studio (wolumen lsdata). Katalog files/ kopiuj osobno (np. rsync).
#
#   scripts/backup.sh [ile_kopii_zostawic=14]
#
# Wynik: backups/<data>_db.sql.gz i backups/<data>_lsdata.tar.gz
# Na serwerze z crona, np. codziennie o 3:00:
#   0 3 * * * /home/<uzytkownik>/jemiola-labeler/scripts/backup.sh >> /home/<uzytkownik>/jemiola-labeler/backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."

KEEP="${1:-14}"
STAMP=$(date +%Y-%m-%d_%H%M)
mkdir -p backups
umask 077  # kopie zawieraja dane i hasla - tylko dla wlasciciela

user=$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2 || true)
db=$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2 || true)
docker compose exec -T db pg_dump -U "${user:-labelstudio}" "${db:-labelstudio}" | gzip > "backups/${STAMP}_db.sql.gz.part"
mv "backups/${STAMP}_db.sql.gz.part" "backups/${STAMP}_db.sql.gz"

# Archiwum przez stdout: plik nalezy do uzytkownika hosta, nie do roota z kontenera.
docker run --rm -v jemiola-labeler_lsdata:/data:ro alpine:3 \
  tar czf - -C /data . > "backups/${STAMP}_lsdata.tar.gz.part"
mv "backups/${STAMP}_lsdata.tar.gz.part" "backups/${STAMP}_lsdata.tar.gz"

# Zostaw KEEP najnowszych kopii kazdego rodzaju.
for kind in db.sql.gz lsdata.tar.gz; do
  ls -1t backups/*_"$kind" 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
done
echo "$(date '+%F %T') kopia: backups/${STAMP}_{db.sql.gz,lsdata.tar.gz}"
ls -lh "backups/${STAMP}"_* | awk '{print "  " $5 "  " $NF}'
