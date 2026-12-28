#!/usr/bin/env bash
# DroidPulse — desinstalador Linux (seguro por padrão).
#
# Padrão: para os containers SEM apagar volumes, remove app/serviço/comando/
# atalho e PRESERVA um backup do .env em <install-dir>/dados-preservados/.
# Só apaga dados de verdade com --purge-data (+ confirmação explícita).
#
#   ./uninstall.sh --dry-run       mostra o que faria, não altera nada
#   ./uninstall.sh                 desinstala preservando dados
#   ./uninstall.sh --purge-data    apaga também volumes e o diretório inteiro
set -euo pipefail

INSTALL_DIR="${DROIDPULSE_HOME:-$HOME/.local/share/droidpulse}"
DRY_RUN=0
PURGE_DATA=0
ASSUME_YES=0

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run|--check) DRY_RUN=1 ;;
    --purge-data) PURGE_DATA=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --install-dir) INSTALL_DIR="${2:?--install-dir exige um caminho}"; shift ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Opção desconhecida: $1" >&2; exit 2 ;;
  esac
  shift
done

APP_DIR="$INSTALL_DIR/app"
UNIT_FILE="$HOME/.config/systemd/user/droidpulse.service"
BIN_FILE="$HOME/.local/bin/droidpulse"
DESKTOP_FILE="$HOME/.local/share/applications/droidpulse.desktop"

run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    printf '  [dry-run] %s\n' "$*"
  else
    printf '  $ %s\n' "$*"
    "$@"
  fi
}

# Trava de segurança: só apaga diretório que o instalador marcou como nosso.
if [ ! -f "$INSTALL_DIR/.droidpulse-install" ]; then
  echo "ERRO: $INSTALL_DIR não tem o marcador .droidpulse-install." >&2
  echo "Recusando apagar um diretório que não foi criado pelo instalador do DroidPulse." >&2
  echo "Se a instalação é antiga/manual, remova à mão após conferir o conteúdo." >&2
  exit 1
fi
case "$INSTALL_DIR" in
  "/"|"$HOME"|"$HOME/"|"")
    echo "ERRO: --install-dir perigoso demais: '$INSTALL_DIR'" >&2; exit 1 ;;
esac

echo "Desinstalando DroidPulse de $INSTALL_DIR"
[ "$DRY_RUN" -eq 1 ] && echo "(--dry-run: nada será alterado)"

if [ "$PURGE_DATA" -eq 1 ] && [ "$DRY_RUN" -eq 0 ] && [ "$ASSUME_YES" -eq 0 ]; then
  echo "ATENÇÃO: --purge-data apaga volumes do Postgres/backups/redroid e o .env. Sem volta."
  printf 'Digite APAGAR para confirmar: '
  read -r answer || answer=""
  [ "$answer" = "APAGAR" ] || { echo "Cancelado."; exit 1; }
fi

# 1. Para a stack (com ou sem volumes)
if [ -f "$APP_DIR/docker-compose.yml" ] && command -v docker >/dev/null 2>&1; then
  # Inclui o override do redroid (se existir) para o volume dele entrar no -v.
  COMPOSE_FILES=(-f "$APP_DIR/docker-compose.yml")
  if [ -f "$APP_DIR/installer/linux/docker-compose.redroid.local.yml" ]; then
    COMPOSE_FILES+=(-f "$APP_DIR/installer/linux/docker-compose.redroid.local.yml")
  fi
  if [ "$PURGE_DATA" -eq 1 ]; then
    run docker compose --project-directory "$APP_DIR" "${COMPOSE_FILES[@]}" down -v --remove-orphans
  else
    run docker compose --project-directory "$APP_DIR" "${COMPOSE_FILES[@]}" down --remove-orphans
  fi
else
  echo "  Docker/app não encontrados; pulando parada dos containers."
fi

# 2. Serviço systemd de usuário + comando + atalho
SYSTEMD_USER_OK=0
if command -v systemctl >/dev/null 2>&1 && timeout 5 systemctl --user show-environment >/dev/null 2>&1; then
  SYSTEMD_USER_OK=1
fi
if [ "$SYSTEMD_USER_OK" -eq 1 ] || [ "$DRY_RUN" -eq 1 ]; then
  run systemctl --user disable --now droidpulse.service || true
fi
run rm -f "$UNIT_FILE" "$BIN_FILE" "$DESKTOP_FILE"
if [ "$SYSTEMD_USER_OK" -eq 1 ] || [ "$DRY_RUN" -eq 1 ]; then
  run systemctl --user daemon-reload || true
fi

# 3. Arquivos do app / dados
if [ "$PURGE_DATA" -eq 1 ]; then
  run rm -rf "$INSTALL_DIR"
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "(dry-run) Seria removido por completo (incluindo dados e volumes)."
  else
    echo "DroidPulse removido por completo (incluindo dados e volumes)."
  fi
else
  PRESERVE_DIR="$INSTALL_DIR/dados-preservados"
  if [ -f "$APP_DIR/.env" ]; then
    run mkdir -p "$PRESERVE_DIR"
    run cp "$APP_DIR/.env" "$PRESERVE_DIR/env.backup"
    if [ "$DRY_RUN" -eq 0 ]; then chmod 600 "$PRESERVE_DIR/env.backup"; fi
  fi
  run rm -rf "$APP_DIR" "$INSTALL_DIR/.with-redroid"
  echo ""
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "(dry-run) Seria desinstalado preservando:"
  else
    echo "DroidPulse desinstalado. Dados preservados:"
  fi
  echo "  - Volumes Docker (Postgres/backups/redroid): intactos"
  echo "  - Backup do .env: $PRESERVE_DIR/env.backup (segredos locais; guarde ou apague)"
  echo "Para apagar tudo depois: ./uninstall.sh --purge-data"
  echo "Para reinstalar reaproveitando: copie env.backup para app/.env após instalar."
fi
