#!/usr/bin/env bash
# DroidPulse — controle local (Linux). Instalado como ~/.local/bin/droidpulse.
#
#   droidpulse start [--redroid]   sobe painel/API/worker/Postgres (+1 redroid)
#   droidpulse stop                para os containers (volumes/dados preservados)
#   droidpulse restart             stop + start
#   droidpulse status              containers + health da API/painel
#   droidpulse logs [serviço]      logs (Ctrl+C sai, não para nada)
#   droidpulse open                abre http://localhost:3000 no navegador
#   droidpulse doctor              diagnóstico rápido (binder/KVM/GPU/docker)
set -euo pipefail

INSTALL_DIR="${DROIDPULSE_HOME:-$HOME/.local/share/droidpulse}"
APP_DIR="$INSTALL_DIR/app"
PANEL_URL="http://localhost:3000"
HEALTH_URL="http://127.0.0.1:8000/health"
REDROID_FLAG="$INSTALL_DIR/.with-redroid"

die() { echo "ERRO: $*" >&2; exit 1; }

compose() {
  # Inclui o override do redroid somente se o usuário optou por ele.
  if [ -f "$REDROID_FLAG" ] && [ -f "$APP_DIR/installer/linux/docker-compose.redroid.local.yml" ]; then
    docker compose -f "$APP_DIR/docker-compose.yml" \
                   -f "$APP_DIR/installer/linux/docker-compose.redroid.local.yml" "$@"
  else
    docker compose -f "$APP_DIR/docker-compose.yml" "$@"
  fi
}

require_install() {
  [ -f "$APP_DIR/docker-compose.yml" ] || die "DroidPulse não encontrado em $APP_DIR. Rode installer/linux/install.sh primeiro."
  [ -f "$APP_DIR/.env" ] || die "$APP_DIR/.env ausente. Rode o instalador para gerar os segredos locais."
  command -v docker >/dev/null 2>&1 || die "Docker não instalado. Rode installer/linux/install.sh."
  timeout 10 docker info >/dev/null 2>&1 || die "Daemon Docker inacessível. Tente: sudo systemctl start docker; e confira o grupo 'docker' (relogar após usermod)."
}

wait_health() {
  local i
  for i in $(seq 1 60); do
    if curl -fsS --max-time 2 "$HEALTH_URL" >/dev/null 2>&1; then
      echo "API saudável: $HEALTH_URL"
      return 0
    fi
    sleep 2
  done
  echo "AVISO: API ainda não respondeu em $HEALTH_URL — veja: droidpulse logs backend" >&2
  return 0
}

cmd_start() {
  require_install
  if [ "${1:-}" = "--redroid" ]; then
    cat <<'EOF'
AVISO redroid: container privileged + binder do kernel do host.
- ADB fica só na rede interna do Compose (nenhuma porta publicada). Nunca exponha 5555.
- Depois de subir, no .env: DROIDPULSE_PROVIDER=redroid e vincule o aparelho com
  provider=redroid, external_device_id=redroid-1:5555. Reinicie com: droidpulse restart
EOF
    if [ ! -e /dev/binder ] && [ ! -e /dev/binderfs/binder ] && ! grep -qs binder /proc/filesystems; then
      die "binder não detectado neste kernel; redroid não vai subir. Veja 'droidpulse doctor' e o README do instalador."
    fi
    mkdir -p "$INSTALL_DIR"
    : > "$REDROID_FLAG"
  fi
  ( cd "$APP_DIR" && compose up -d --build )
  wait_health
  echo "Painel: $PANEL_URL  |  Portal do cliente: $PANEL_URL/cliente"
}

cmd_stop() {
  require_install
  ( cd "$APP_DIR" && compose down )
  echo "Parado. Volumes (Postgres, backups, dados do redroid) preservados."
}

cmd_status() {
  require_install
  ( cd "$APP_DIR" && compose ps ) || true
  if curl -fsS --max-time 3 "$HEALTH_URL" >/dev/null 2>&1; then
    echo "API: OK ($HEALTH_URL)"
  else
    echo "API: sem resposta em $HEALTH_URL"
  fi
  if curl -fsS --max-time 3 -o /dev/null "$PANEL_URL" 2>/dev/null; then
    echo "Painel: OK ($PANEL_URL)"
  else
    echo "Painel: sem resposta em $PANEL_URL"
  fi
  [ -f "$REDROID_FLAG" ] && echo "Redroid local: HABILITADO (1 aparelho, ADB só na rede interna)" \
                         || echo "Redroid local: desligado (ative com: droidpulse start --redroid)"
  grep -E '^DROIDPULSE_PROVIDER=' "$APP_DIR/.env" 2>/dev/null | sed 's/^/Provedor no .env: /' || true
}

cmd_logs() {
  require_install
  cd "$APP_DIR"
  if [ $# -gt 0 ]; then compose logs -f --tail 200 "$@"; else compose logs -f --tail 200; fi
}

cmd_open() {
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$PANEL_URL" >/dev/null 2>&1 &
  else
    echo "Abra no navegador: $PANEL_URL"
  fi
}

cmd_doctor() {
  echo "== DroidPulse doctor =="
  echo "Kernel: $(uname -r) | $(uname -m) | núcleos: $(nproc 2>/dev/null || echo '?')"
  awk '/MemTotal/ {printf "RAM total: %.1f GB\n", $2/1024/1024}' /proc/meminfo
  [ -e /dev/kvm ] && echo "KVM: /dev/kvm presente" || echo "KVM: /dev/kvm AUSENTE"
  if [ -e /dev/binder ] || [ -e /dev/binderfs/binder ] || grep -qs binder /proc/filesystems; then
    echo "binder: presente (redroid pode ser testado)"
  else
    echo "binder: AUSENTE (redroid não sobe; veja linux-modules-extra + modprobe binder_linux)"
  fi
  [ -e /dev/ashmem ] && echo "ashmem: presente" || echo "ashmem: ausente (imagens novas usam memfd)"
  if ls /dev/dri/renderD* >/dev/null 2>&1; then echo "GPU: render node em /dev/dri"; else echo "GPU: sem render node (software/guest)"; fi
  command -v docker >/dev/null 2>&1 && docker --version || echo "Docker: AUSENTE"
  docker compose version 2>/dev/null || echo "Docker Compose v2: AUSENTE"
  command -v adb >/dev/null 2>&1 && adb --version 2>/dev/null | head -n1 || echo "ADB no host: ausente (opcional)"
}

case "${1:-status}" in
  start)   shift; cmd_start "$@" ;;
  stop)    cmd_stop ;;
  restart) cmd_stop; cmd_start ;;
  status)  cmd_status ;;
  logs)    shift; cmd_logs "$@" ;;
  open)    cmd_open ;;
  doctor)  cmd_doctor ;;
  -h|--help|help)
    sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) echo "Comando desconhecido: $1 (use start|stop|restart|status|logs|open|doctor)" >&2; exit 2 ;;
esac
