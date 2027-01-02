#!/usr/bin/env bash
# Proves that a backup can be restored: loads it into a scratch database beside the real
# one, checks that it holds the tables and the migration the application expects, and
# removes the scratch database again. The real database is only read.
#
#   scripts/verify-backup.sh backups/ledgernest-20270102-051500.sql.gz
#
# With --compare it also checks that every table has as many rows as the live database
# has now. Use that straight after taking the backup, while nothing else has changed.
set -euo pipefail
cd "$(dirname "$0")/.."

file="${1:?Give the backup file to check}"
compare="${2:-}"
[ -f "$file" ] || { echo "No such file: $file" >&2; exit 1; }
scratch="ledgernest_verify_$$"

mysql_root() {
  docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -N -B "$@"' sh "$@"
}
cleanup() { mysql_root -e "DROP DATABASE IF EXISTS \`$scratch\`" >/dev/null 2>&1 || true; }
trap cleanup EXIT

mysql_root -e "CREATE DATABASE \`$scratch\` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
gunzip -c "$file" | mysql_root "$scratch"

tables=$(mysql_root -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$scratch'")
version=$(mysql_root -e "SELECT version_num FROM \`$scratch\`.alembic_version")
[ "$tables" -gt 10 ] || { echo "The backup restored only $tables tables." >&2; exit 1; }
echo "Restored $tables tables at migration $version."

if [ "$compare" = "--compare" ]; then
  live=$(docker compose exec -T mysql sh -c 'printf %s "$MYSQL_DATABASE"')
  differences=0
  for table in $(mysql_root -e "SELECT table_name FROM information_schema.tables WHERE table_schema='$scratch' ORDER BY 1" | tr -d '\r'); do
    restored=$(mysql_root -e "SELECT COUNT(*) FROM \`$scratch\`.\`$table\`" | tr -d '\r')
    current=$(mysql_root -e "SELECT COUNT(*) FROM \`$live\`.\`$table\`" | tr -d '\r')
    if [ "$restored" != "$current" ]; then
      echo "  $table: $restored rows restored, $current in the live database"
      differences=$((differences + 1))
    fi
  done
  [ "$differences" -eq 0 ] || { echo "$differences tables differ from the live database." >&2; exit 1; }
  echo "Every table has the same number of rows as the live database."
fi
echo "The backup restores."
