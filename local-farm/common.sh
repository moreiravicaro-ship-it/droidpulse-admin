#!/usr/bin/env bash
# Funções comuns dos scripts da farm local.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
die() { echo "ERRO: $*" >&2; exit 1; }
require_docker() {
  command -v docker >/dev/null 2>&1 || die "Docker não instalado. Rode ./install.sh"
  docker compose version >/dev/null 2>&1 || die "Docker Compose v2 não encontrado. Rode ./install.sh"
  timeout 10 docker info >/dev/null 2>&1 || die "Daemon Docker inacessível. Tente: sudo systemctl start docker (e relogue após entrar no grupo docker)"
}
ensure_env() {
  if [ ! -f .env ]; then
    cp .env.example .env
    chmod 600 .env
    echo "Criado .env a partir de .env.example (sem segredos)."
  fi
}
check_binder() {
  if [ -e /dev/binder ] || [ -e /dev/binderfs/binder ] || grep -qs binder /proc/filesystems; then
    echo "binder: presente"
  else
    echo "AVISO: binder não detectado; redroid provavelmente não sobe neste kernel." >&2
    echo "Veja o guia LOCAL-FARM.md (linux-modules-extra + modprobe binder_linux)." >&2
    return 1
  fi
}
