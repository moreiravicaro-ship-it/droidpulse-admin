#!/usr/bin/env bash
# Diagnostica o Ubuntu e prepara a farm local. Não abre portas, não expõe ADB.
# Uso: ./install.sh [--check]   (--check só diagnostica, sem instalar nada)
set -euo pipefail
source "$(dirname "$0")/common.sh"
CHECK_ONLY=0; [ "${1:-}" = "--check" ] && CHECK_ONLY=1

echo "== DroidPulse farm local: diagnóstico =="
echo "Sistema: $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-desconhecido}") | kernel $(uname -r) | $(uname -m)"
echo "CPU: $(nproc) threads | RAM: $(awk '/MemTotal/{printf "%.1f GB", $2/1024/1024}' /proc/meminfo) | disco livre: $(df -h . | awk 'NR==2{print $4}')"
[ -e /dev/kvm ] && echo "KVM: presente" || echo "KVM: AUSENTE (ative virtualização na BIOS)"
check_binder || true
if grep -qs memfd /proc/filesystems || [ -e /dev/ashmem ]; then echo "ashmem/memfd: presente"; else echo "ashmem/memfd: não detectado"; fi
command -v docker >/dev/null 2>&1 && docker --version || echo "Docker: AUSENTE"
docker compose version 2>/dev/null || echo "Docker Compose v2: AUSENTE"

if [ "$CHECK_ONLY" = "1" ]; then
  echo "Modo --check: nada foi instalado ou alterado."
  exit 0
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker não encontrado. Instalação requer sudo e confirmação."
  read -r -p "Instalar Docker Engine + Compose pelo repositório oficial? [s/N] " answer
  case "$answer" in
    s|S|sim|SIM)
      sudo apt-get update
      sudo apt-get install -y ca-certificates curl gnupg
      sudo install -m 0755 -d /etc/apt/keyrings
      curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
      sudo chmod a+r /etc/apt/keyrings/docker.gpg
      echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
        | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
      sudo apt-get update
      sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
      sudo systemctl enable --now docker
      sudo usermod -aG docker "$USER"
      echo "Docker instalado. Saia e entre de novo na sessão para usar sem sudo."
      ;;
    *) die "Instalação cancelada pelo operador." ;;
  esac
fi

ensure_env
require_docker
docker compose config >/dev/null
echo "Compose válido. Próximos passos:"
echo "  1) No admin na nuvem, crie o nó da farm e gere o código de pareamento."
echo "  2) ./pair.sh <código>"
echo "  3) ./start.sh && ./status.sh"
