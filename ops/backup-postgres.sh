#!/bin/sh
# Backup PostgreSQL custom-format, cifrado e com checksum.
# Requer DATABASE_URL e BACKUP_ENCRYPTION_PASSPHRASE no ambiente.
set -eu
umask 077
: "${DATABASE_URL:?defina DATABASE_URL}"
: "${BACKUP_ENCRYPTION_PASSPHRASE:?defina BACKUP_ENCRYPTION_PASSPHRASE}"
command -v pg_dump >/dev/null || { echo "pg_dump não encontrado" >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl não encontrado" >&2; exit 1; }
out_dir="${BACKUP_DIR:-./backups}"
mkdir -p "$out_dir"
stamp="$(date -u +%Y%m%d-%H%M%S)"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT INT TERM
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$tmp"
out="$out_dir/droidpulse-$stamp.dump.enc"
openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_ENCRYPTION_PASSPHRASE -in "$tmp" -out "$out.tmp"
mv "$out.tmp" "$out"
sha256sum "$out" > "$out.sha256"
printf '{"status":"ok","file":"%s","created_at_utc":"%s"}\n' "$out" "$stamp"
