#!/usr/bin/env bash
# Writes a compressed copy of the database to ./backups.
#
#   scripts/backup.sh                 one backup, named by the time it was taken
#   KEEP_DAYS=30 scripts/backup.sh    and delete backups older than 30 days
#
# Run it from the repository, on the machine where `docker compose` runs the stack. The
# database keeps working while it runs. Copy the files somewhere else as well: a backup
# on the same disk as the database is lost with it.
#
# The backup does not hold SECRET_KEY from .env. Keep that safe separately: without it,
# two-factor secrets and stored API keys in a restored database cannot be read.
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p backups
file="backups/ledgernest-$(date -u +%Y%m%d-%H%M%S).sql.gz"

# The password goes through the environment inside the container, not the command line.
docker compose exec -T mysql sh -c \
  'MYSQL_PWD="$MYSQL_PASSWORD" exec mysqldump --single-transaction --no-tablespaces \
     --default-character-set=utf8mb4 -u"$MYSQL_USER" "$MYSQL_DATABASE"' \
  | gzip > "$file.part"

# A dump that stopped half-way has no closing line.
if ! gunzip -c "$file.part" | tail -n 1 | grep -q "Dump completed"; then
  rm -f "$file.part"
  echo "The backup did not finish. Nothing was kept." >&2
  exit 1
fi
mv "$file.part" "$file"
echo "Backup written: $file ($(du -h "$file" | cut -f1))"

if [ -n "${KEEP_DAYS:-}" ]; then
  find backups -name 'ledgernest-*.sql.gz' -mtime +"$KEEP_DAYS" -print -delete
fi
