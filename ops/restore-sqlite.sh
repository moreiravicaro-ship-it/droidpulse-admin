#!/bin/sh
# Restaura SQLite cifrado para TARGET_SQLITE_PATH (não sobrescreve sem confirmação).
set -eu
umask 077
: "${TARGET_SQLITE_PATH:?defina TARGET_SQLITE_PATH}"
: "${BACKUP_ENCRYPTION_PASSPHRASE:?defina BACKUP_ENCRYPTION_PASSPHRASE}"
[ "${CONFIRM_RESTORE:-}" = "RESTAURAR" ] || { echo "Defina CONFIRM_RESTORE=RESTAURAR" >&2; exit 1; }
[ "$#" -eq 1 ] || { echo "Uso: $0 arquivo.db.enc" >&2; exit 1; }
file="$1"
[ -f "$file" ] || { echo "arquivo não encontrado" >&2; exit 1; }
if [ -f "$file.sha256" ]; then
  (cd "$(dirname "$file")" && sha256sum -c "$(basename "$file").sha256" >/dev/null)
fi
mkdir -p "$(dirname "$TARGET_SQLITE_PATH")"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT INT TERM
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_ENCRYPTION_PASSPHRASE -in "$file" -out "$tmp"
python3 - "$tmp" <<'PY'
import sqlite3, sys
conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
result = conn.execute("PRAGMA integrity_check").fetchone()[0]
conn.close()
if result != "ok":
    raise SystemExit(f"integrity_check falhou: {result}")
PY
cp "$tmp" "$TARGET_SQLITE_PATH.tmp"
mv "$TARGET_SQLITE_PATH.tmp" "$TARGET_SQLITE_PATH"
echo '{"status":"restored"}'
