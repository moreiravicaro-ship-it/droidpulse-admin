#!/bin/sh
# Restaura backup cifrado em TARGET_DATABASE_URL.
# Uso: CONFIRM_RESTORE=RESTAURAR ./ops/restore-postgres.sh arquivo.dump.enc
# Faça snapshot do destino antes. Não use em produção sem janela/rollback.
set -eu
umask 077
: "${TARGET_DATABASE_URL:?defina TARGET_DATABASE_URL}"
: "${BACKUP_ENCRYPTION_PASSPHRASE:?defina BACKUP_ENCRYPTION_PASSPHRASE}"
[ "${CONFIRM_RESTORE:-}" = "RESTAURAR" ] || { echo "Defina CONFIRM_RESTORE=RESTAURAR" >&2; exit 1; }
[ "$#" -eq 1 ] || { echo "Uso: $0 arquivo.dump.enc" >&2; exit 1; }
command -v pg_restore >/dev/null || { echo "pg_restore não encontrado" >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl não encontrado" >&2; exit 1; }
file="$1"
[ -f "$file" ] || { echo "arquivo não encontrado" >&2; exit 1; }
if [ -f "$file.sha256" ]; then
  (cd "$(dirname "$file")" && sha256sum -c "$(basename "$file").sha256" >/dev/null)
else
  echo "AVISO: checksum .sha256 ausente" >&2
fi
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT INT TERM
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_ENCRYPTION_PASSPHRASE -in "$file" -out "$tmp"
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$TARGET_DATABASE_URL" "$tmp"
echo '{"status":"restored"}'
