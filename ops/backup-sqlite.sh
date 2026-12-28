#!/bin/sh
# Backup consistente do SQLite temporário, cifrado e com checksum.
set -eu
umask 077
: "${SOURCE_SQLITE_PATH:?defina SOURCE_SQLITE_PATH}"
: "${BACKUP_ENCRYPTION_PASSPHRASE:?defina BACKUP_ENCRYPTION_PASSPHRASE}"
command -v openssl >/dev/null || { echo "openssl não encontrado" >&2; exit 1; }
out_dir="${BACKUP_DIR:-./backups}"
mkdir -p "$out_dir"
stamp="$(date -u +%Y%m%d-%H%M%S)"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT INT TERM
SOURCE_SQLITE_PATH="$SOURCE_SQLITE_PATH" BACKUP_TMP="$tmp" python3 - <<'PY'
import os, sqlite3
source = sqlite3.connect(f"file:{os.environ['SOURCE_SQLITE_PATH']}?mode=ro", uri=True)
target = sqlite3.connect(os.environ["BACKUP_TMP"])
with target:
    source.backup(target)
target.close(); source.close()
PY
out="$out_dir/droidpulse-sqlite-$stamp.db.enc"
openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_ENCRYPTION_PASSPHRASE -in "$tmp" -out "$out.tmp"
mv "$out.tmp" "$out"
sha256sum "$out" > "$out.sha256"
printf '{"status":"ok","file":"%s","created_at_utc":"%s"}\n' "$out" "$stamp"
