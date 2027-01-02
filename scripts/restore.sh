#!/usr/bin/env bash
# Replaces the database with a backup. Everything entered since that backup is lost.
#
#   scripts/restore.sh backups/ledgernest-20270102-051500.sql.gz --replace-all-data
#
# It stops the API and the worker, so nobody writes while it runs; takes a backup of the
# database as it is now, in case this was a mistake; loads the file; and starts the
# stack again, which also brings the database up to the current migration.
set -euo pipefail
cd "$(dirname "$0")/.."

file="${1:?Give the backup file to restore}"
[ -f "$file" ] || { echo "No such file: $file" >&2; exit 1; }
if [ "${2:-}" != "--replace-all-data" ]; then
  echo "This replaces everything in the database with $file." >&2
  echo "Run it again with --replace-all-data to go ahead." >&2
  exit 1
fi

docker compose stop web api worker
scripts/backup.sh
docker compose exec -T mysql sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "DROP DATABASE \`$MYSQL_DATABASE\`; CREATE DATABASE \`$MYSQL_DATABASE\` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"'
gunzip -c "$file" | docker compose exec -T mysql sh -c \
  'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql -u"$MYSQL_USER" "$MYSQL_DATABASE"'
docker compose up -d
echo "Restored from $file. The stack is starting again."
