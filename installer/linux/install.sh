#!/usr/bin/env bash
# DroidPulse — instalador Linux (Ubuntu/Debian), idempotente.
#
# Uso:
#   ./install.sh --check        # só diagnóstico: sem rede, sem sudo, sem escrever nada
#   ./install.sh --dry-run      # diagnóstico + mostra o que faria (não escreve nada)
#   ./install.sh                # instala (pede confirmação antes de sudo/apt)
#   ./install.sh --yes          # confirma antecipadamente apt/grupo docker/systemd
#
# O que ele faz:
#   1. Diagnostica CPU/RAM/disco/KVM/binder/memfd/GPU/Docker/ADB.
#   2. Instala Docker/Compose/ADB via apt SOMENTE com confirmação (sudo).
#   3. Copia o app para ~/.local/share/droidpulse/app (preserva .env existente).
#   4. Gera .env local com segredos aleatórios (nunca exibidos) e chmod 600.
#   5. Cria serviço systemd de usuário (sem root) e comando `droidpulse`.
#   6. Sobe painel+API+worker+Postgres via docker compose (127.0.0.1:3000/8000),
#      provedor "simulated" por padrão. Redroid é opt-in separado (ver README).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_SOURCE="$(cd "$SCRIPT_DIR/../.." && pwd)"

MODE="install"            # install | check | dry-run
ASSUME_YES=0
NO_START=0
ENABLE_SERVICE=0
PROMPT_ADMIN_PASSWORD=0
INSTALL_DIR="${DROIDPULSE_HOME:-$HOME/.local/share/droidpulse}"
SOURCE_DIR="$DEFAULT_SOURCE"
ADMIN_EMAIL="admin@localhost"

usage() {
  cat <<'EOF'
DroidPulse — instalador Linux (Ubuntu/Debian)

  --check                    Só diagnóstico (sem rede, sem sudo, sem escrever)
  --dry-run                  Diagnóstico + plano de instalação (não escreve)
  --yes                      Confirma antecipadamente apt/sudo/systemd
  --install-dir DIR          Padrão: ~/.local/share/droidpulse
  --source-dir DIR           Padrão: raiz do repositório (../.. deste script)
  --admin-email EMAIL        E-mail do admin local (padrão: admin@localhost)
  --prompt-admin-password    Pergunta a senha do admin em vez de gerar uma
  --enable-service           Habilita o serviço systemd de usuário (boot/login)
  --no-start                 Não sobe os containers ao final
  -h, --help                 Esta ajuda
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --check) MODE="check" ;;
    --dry-run) MODE="dry-run" ;;
    --yes|-y) ASSUME_YES=1 ;;
    --no-start) NO_START=1 ;;
    --enable-service) ENABLE_SERVICE=1 ;;
    --prompt-admin-password) PROMPT_ADMIN_PASSWORD=1 ;;
    --install-dir) INSTALL_DIR="${2:?--install-dir exige um caminho}"; shift ;;
    --source-dir) SOURCE_DIR="${2:?--source-dir exige um caminho}"; shift ;;
    --admin-email) ADMIN_EMAIL="${2:?--admin-email exige um e-mail}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Opção desconhecida: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

APP_DIR="$INSTALL_DIR/app"
ENV_FILE="$APP_DIR/.env"

ok()   { printf '  [OK]    %s\n' "$*"; }
warn() { printf '  [AVISO] %s\n' "$*"; }
miss() { printf '  [FALTA] %s\n' "$*"; }
info() { printf '%s\n' "$*"; }

confirm() {
  # confirm "pergunta" -> 0 se sim. Sem terminal e sem --yes: responde não.
  local prompt="$1" answer=""
  if [ "$ASSUME_YES" -eq 1 ]; then
    info "  (confirmado via --yes) $prompt"
    return 0
  fi
  if [ ! -t 0 ]; then
    warn "Sem terminal interativo e sem --yes; pulando: $prompt"
    return 1
  fi
  printf '  %s [s/N] ' "$prompt"
  read -r answer || answer=""
  case "$answer" in s|S|sim|SIM|y|Y|yes) return 0 ;; *) return 1 ;; esac
}

# ---------------------------------------------------------------- diagnóstico
HAS_DOCKER=0; HAS_COMPOSE=0; DOCKER_USABLE=0; HAS_ADB=0
BINDER_OK=0; MEMFD_OK=0

diagnose() {
  info "== Diagnóstico do host =="

  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    ok "Sistema: ${PRETTY_NAME:-desconhecido} | kernel $(uname -r) | $(uname -m)"
    case "${ID:-}" in
      ubuntu|debian) : ;;
      *) warn "Distro '${ID:-?}' não é Ubuntu/Debian; apt pode não se aplicar." ;;
    esac
  else
    warn "Sem /etc/os-release; kernel $(uname -r) | $(uname -m)"
  fi

  local cpu_model cores ram_gb disk_free
  cpu_model="$(grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2- | sed 's/^ *//' || true)"
  cores="$(nproc 2>/dev/null || echo '?')"
  ram_gb="$(awk '/MemTotal/ {printf "%.1f", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo '?')"
  disk_free="$(df -h "$HOME" 2>/dev/null | awk 'NR==2 {print $4}' || echo '?')"
  ok "CPU: ${cpu_model:-desconhecida} (${cores} núcleos lógicos)"
  ok "RAM total: ${ram_gb} GB | disco livre em \$HOME: ${disk_free}"
  info "       Referência farm: ~1 núcleo e 1,5–2 GB de RAM por aparelho Android ativo,"
  info "       mais a folga do host/painel. Valide com 1 aparelho antes de escalar."

  if [ -e /dev/kvm ]; then
    if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then
      ok "KVM: /dev/kvm acessível"
    else
      warn "KVM: /dev/kvm existe, mas sem permissão de leitura/escrita para $USER"
    fi
  else
    warn "KVM: /dev/kvm ausente (virtualização desligada na BIOS ou VM sem nested virt)."
    info "       Redroid não depende de KVM (usa binder do kernel), mas emuladores dependem."
  fi
  if grep -qm1 -E ' (vmx|svm) ' /proc/cpuinfo 2>/dev/null; then
    ok "CPU com flags de virtualização (vmx/svm)"
  else
    warn "CPU sem flags vmx/svm visíveis (pode estar mascarado em VM/WSL2)"
  fi

  # binder: requisito central do redroid
  if [ -e /dev/binder ] || [ -e /dev/binderfs/binder ] || grep -qs 'binder' /proc/filesystems; then
    ok "binder: presente (/dev/binder, binderfs ou /proc/filesystems)"
    BINDER_OK=1
  elif lsmod 2>/dev/null | grep -q '^binder_linux'; then
    ok "binder: módulo binder_linux carregado"
    BINDER_OK=1
  else
    miss "binder: NÃO detectado — redroid não vai subir neste kernel como está."
    info "       Ubuntu: sudo apt install linux-modules-extra-\$(uname -r) e depois"
    info "       sudo modprobe binder_linux devices=\"binder,hwbinder,vndbinder\""
    info "       (este instalador NÃO carrega módulo de kernel sozinho)."
  fi

  # ashmem (antigo) ou memfd (substituto moderno)
  if [ -e /dev/ashmem ]; then
    ok "ashmem: /dev/ashmem presente"
    MEMFD_OK=1
  elif [ -r "/boot/config-$(uname -r)" ] && grep -qs '^CONFIG_MEMFD_CREATE=y' "/boot/config-$(uname -r)"; then
    ok "memfd: CONFIG_MEMFD_CREATE=y no kernel (substitui o ashmem nas imagens novas)"
    MEMFD_OK=1
  else
    warn "ashmem/memfd: não confirmado. Imagens redroid recentes usam memfd;"
    info "       se o container morrer no boot, tente: sudo modprobe ashmem_linux"
  fi

  if [ -d /dev/dri ] && ls /dev/dri/renderD* >/dev/null 2>&1; then
    ok "GPU: /dev/dri com render node presente"
  else
    warn "GPU: sem render node em /dev/dri — redroid usaria renderização por software (guest),"
    info "       o que consome CPU em vídeo/TikTok. GPU de host ajuda, mas não é requisito p/ testar 1."
  fi
  if command -v lspci >/dev/null 2>&1; then
    local gpu
    gpu="$(lspci 2>/dev/null | grep -iE 'vga|3d controller|display' | head -n 2 || true)"
    [ -n "$gpu" ] && info "       lspci: $(printf '%s' "$gpu" | tr '\n' ';')"
  fi

  if command -v docker >/dev/null 2>&1; then
    HAS_DOCKER=1
    ok "Docker: $(docker --version 2>/dev/null || echo presente)"
    if docker compose version >/dev/null 2>&1; then
      HAS_COMPOSE=1
      ok "Docker Compose v2: $(docker compose version --short 2>/dev/null || echo presente)"
    else
      miss "Docker Compose v2: plugin 'docker compose' não responde"
    fi
    if timeout 10 docker info >/dev/null 2>&1; then
      DOCKER_USABLE=1
      ok "Daemon Docker: acessível por $USER"
    else
      warn "Daemon Docker: não acessível (serviço parado ou $USER fora do grupo 'docker')."
      info "       Correções: sudo systemctl enable --now docker  |  sudo usermod -aG docker \$USER (relogar depois)"
    fi
  else
    miss "Docker: não instalado"
  fi

  if command -v adb >/dev/null 2>&1; then
    HAS_ADB=1
    ok "ADB: $(adb --version 2>/dev/null | head -n1 || echo presente)"
  else
    warn "ADB: não instalado no host (o worker já traz adb no container; host é p/ diagnóstico manual)"
  fi

  for tool in git node python3; do
    if command -v "$tool" >/dev/null 2>&1; then
      ok "$tool: $($tool --version 2>&1 | head -n1)"
    else
      warn "$tool: ausente (opcional — painel/API rodam em container)"
    fi
  done

  if command -v systemctl >/dev/null 2>&1 && timeout 5 systemctl --user show-environment >/dev/null 2>&1; then
    ok "systemd de usuário: disponível (serviço sem root)"
  else
    warn "systemd de usuário: indisponível nesta sessão (WSL2 antigo/container?); use o comando droidpulse manual"
  fi

  local port
  for port in 3000 8000; do
    if command -v ss >/dev/null 2>&1 && ss -ltn 2>/dev/null | grep -q ":$port "; then
      warn "Porta $port já em uso (outro serviço ou DroidPulse já rodando)"
    else
      ok "Porta $port livre"
    fi
  done

  info ""
  if [ "$BINDER_OK" -eq 1 ]; then
    info "Veredito redroid: binder detectado — vale testar 1 aparelho (installer/linux/docker-compose.redroid.local.yml)."
  else
    info "Veredito redroid: binder NÃO detectado — painel/simulated/VMOS funcionam, farm local não, até resolver o kernel."
  fi
  info "Painel local: http://localhost:3000  |  Portal do cliente: http://localhost:3000/cliente"
  info "API/health:   http://127.0.0.1:8000/health  (só loopback, nada exposto na rede)"
}

# ------------------------------------------------------------------ segredos
rand_b64() { # rand_b64 BYTES -> base64url sem padding
  head -c "$1" /dev/urandom | base64 | tr '+/' '-_' | tr -d '=\n'
}
rand_fernet() { # chave Fernet = 32 bytes em base64url COM padding (44 chars)
  head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '\n'
}

write_env() {
  local admin_password
  if [ "$PROMPT_ADMIN_PASSWORD" -eq 1 ]; then
    printf 'Senha do admin (%s) — não será exibida: ' "$ADMIN_EMAIL" >&2
    read -r -s admin_password; printf '\n' >&2
    [ -n "$admin_password" ] || { echo "Senha vazia; abortando." >&2; exit 1; }
  else
    admin_password="$(rand_b64 18)"
  fi
  umask 077
  cat > "$ENV_FILE" <<EOF
# DroidPulse — .env LOCAL gerado pelo instalador em $(date '+%Y-%m-%d %H:%M:%S %z').
# Segredos aleatórios desta máquina. NUNCA commite, nunca compartilhe.
# Para entrar no painel, leia DROIDPULSE_ADMIN_PASSWORD neste arquivo.
PANEL_DOMAIN=localhost
API_DOMAIN=localhost
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
DROIDPULSE_CORS_ORIGINS=http://localhost:3000

DROIDPULSE_ADMIN_EMAIL=$ADMIN_EMAIL
DROIDPULSE_ADMIN_PASSWORD=$admin_password
DROIDPULSE_ADMIN_TOKEN=$(rand_b64 36)
DROIDPULSE_SECRET_KEY=$(rand_fernet)

POSTGRES_DB=droidpulse
POSTGRES_USER=droidpulse
POSTGRES_PASSWORD=$(rand_b64 24)
BACKUP_INTERVAL_SECONDS=86400
BACKUP_RETENTION_DAYS=14

# simulated = sem custo/sem Android real (padrão seguro).
# vmos = Android alugado (preencha as chaves). redroid = farm local (ver README).
DROIDPULSE_PROVIDER=simulated
VMOS_BASE_URL=https://api.vmoscloud.com
VMOS_ACCESS_KEY=
VMOS_SECRET_KEY=
REDROID_ADB_HOST=
DROIDPULSE_WORKER_POLL_SECONDS=2
EOF
  chmod 600 "$ENV_FILE"
}

# ------------------------------------------------------------------- cópia
copy_app() {
  mkdir -p "$APP_DIR"
  local src_real app_real
  src_real="$(cd "$SOURCE_DIR" && pwd)"
  app_real="$(cd "$APP_DIR" && pwd)"
  if [ "$src_real" = "$app_real" ]; then
    info "Fonte já é o diretório do app; cópia pulada."
    return 0
  fi
  case "$app_real/" in
    "$src_real"/*)
      echo "ERRO: destino $app_real fica dentro da fonte $src_real; escolha --install-dir fora do repositório." >&2
      exit 1 ;;
  esac
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete \
      --exclude '.git/' --exclude 'node_modules/' --exclude '.next/' \
      --exclude 'backend/.venv/' --exclude '__pycache__/' --exclude '.pytest_cache/' \
      --exclude '.env' --exclude '.env.local' --exclude '*.db' \
      --exclude 'installer/dist/' --exclude 'installer/payload/' \
      "$SOURCE_DIR"/ "$APP_DIR"/
  else
    # Sem rsync: tar com os mesmos excludes (não apaga arquivos removidos da fonte).
    ( cd "$SOURCE_DIR" && tar cf - \
        --exclude='./.git' --exclude='./node_modules' --exclude='./.next' \
        --exclude='./backend/.venv' --exclude='__pycache__' --exclude='./.pytest_cache' \
        --exclude='./.env' --exclude='./.env.local' --exclude='*.db' \
        --exclude='./installer/dist' --exclude='./installer/payload' . ) \
      | ( cd "$APP_DIR" && tar xf - )
  fi
}

install_deps() {
  local pkgs=()
  [ "$HAS_DOCKER" -eq 0 ] && pkgs+=(docker.io)
  [ "$HAS_COMPOSE" -eq 0 ] && pkgs+=(docker-compose-v2)
  [ "$HAS_ADB" -eq 0 ] && pkgs+=(adb)
  if [ "${#pkgs[@]}" -eq 0 ]; then
    if [ "$DOCKER_USABLE" -eq 0 ] && [ "$HAS_DOCKER" -eq 1 ]; then
      warn "Docker existe mas o daemon não responde para $USER."
      if confirm "Adicionar $USER ao grupo 'docker' e habilitar o serviço (sudo)?"; then
        sudo systemctl enable --now docker || true
        sudo usermod -aG docker "$USER"
        warn "Grupo alterado: faça logout/login (ou 'newgrp docker') e rode o instalador de novo."
      fi
    fi
    return 0
  fi
  info "Pacotes faltando: ${pkgs[*]}"
  if ! confirm "Instalar via apt com sudo (${pkgs[*]})?"; then
    warn "Instalação de dependências pulada. Instale manualmente e rode de novo:"
    info "       sudo apt update && sudo apt install -y ${pkgs[*]}"
    info "       sudo systemctl enable --now docker && sudo usermod -aG docker \$USER  # relogar depois"
    return 0
  fi
  sudo apt-get update
  # docker-compose-v2 existe no Ubuntu 22.04+/Debian 12+; se faltar, tenta o nome antigo.
  if ! sudo apt-get install -y "${pkgs[@]}"; then
    warn "apt falhou com: ${pkgs[*]} — tentando alternativa docker-compose (v1)…"
    sudo apt-get install -y docker.io adb || true
    sudo apt-get install -y docker-compose-v2 || sudo apt-get install -y docker-compose || true
  fi
  sudo systemctl enable --now docker || true
  if ! id -nG "$USER" | tr ' ' '\n' | grep -qx docker; then
    if confirm "Adicionar $USER ao grupo 'docker' (evita sudo no dia a dia; exige relogar)?"; then
      sudo usermod -aG docker "$USER"
      warn "Faça logout/login para o grupo valer, depois rode: droidpulse start"
    fi
  fi
}

install_user_units() {
  local unit_dir="$HOME/.config/systemd/user"
  local bin_dir="$HOME/.local/bin"
  local apps_dir="$HOME/.local/share/applications"
  mkdir -p "$unit_dir" "$bin_dir" "$apps_dir"

  cat > "$unit_dir/droidpulse.service" <<EOF
[Unit]
Description=DroidPulse (painel + API + worker + Postgres) via Docker Compose
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$APP_DIR
ExecStart=/bin/sh -c 'exec docker compose up -d'
ExecStop=/bin/sh -c 'exec docker compose down'
TimeoutStartSec=600
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=default.target
EOF

  install -m 0755 "$SCRIPT_DIR/droidpulse.sh" "$bin_dir/droidpulse"

  cat > "$apps_dir/droidpulse.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DroidPulse
Comment=Painel local do DroidPulse (http://localhost:3000)
Exec=xdg-open http://localhost:3000
Icon=utilities-terminal
Terminal=false
Categories=Development;Network;
EOF

  if command -v systemctl >/dev/null 2>&1 && timeout 5 systemctl --user show-environment >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
    if [ "$ENABLE_SERVICE" -eq 1 ] || confirm "Habilitar o serviço systemd de usuário (sobe no login)?"; then
      systemctl --user enable droidpulse.service 2>/dev/null \
        && ok "Serviço habilitado: systemctl --user start|stop|status droidpulse" \
        || warn "Não consegui habilitar o serviço; use o comando 'droidpulse' manualmente."
      info "       Para subir mesmo sem login gráfico: loginctl enable-linger \$USER"
    else
      info "Serviço criado mas não habilitado. Depois: systemctl --user enable --now droidpulse"
    fi
  else
    info "Serviço criado em $unit_dir/droidpulse.service (systemd de usuário indisponível nesta sessão; habilite depois com: systemctl --user enable --now droidpulse)."
  fi
  case ":$PATH:" in
    *":$bin_dir:"*) : ;;
    *) warn "$bin_dir não está no PATH; adicione ao ~/.profile ou use o caminho completo." ;;
  esac
}

start_stack() {
  if [ "$NO_START" -eq 1 ]; then
    info "Subida pulada (--no-start). Depois: droidpulse start"
    return 0
  fi
  if [ "$DOCKER_USABLE" -eq 0 ]; then
    # Pode ter acabado de instalar; retesta uma vez.
    if command -v docker >/dev/null 2>&1 && timeout 10 docker info >/dev/null 2>&1; then
      DOCKER_USABLE=1
    else
      warn "Docker ainda não utilizável; stack não subida. Resolva o daemon/grupo e rode: droidpulse start"
      return 0
    fi
  fi
  info "Subindo containers (primeira vez baixa imagens e compila: pode demorar)…"
  ( cd "$APP_DIR" && docker compose up -d --build )
  local i
  for i in $(seq 1 60); do
    if curl -fsS --max-time 2 http://127.0.0.1:8000/health >/dev/null 2>&1; then
      ok "API saudável: http://127.0.0.1:8000/health"
      break
    fi
    sleep 2
    [ "$i" -eq 60 ] && warn "API ainda não respondeu; veja: droidpulse logs"
  done
}

# ---------------------------------------------------------------------- main
info "DroidPulse — instalador Linux"
info "Fonte:   $SOURCE_DIR"
info "Destino: $INSTALL_DIR"
info ""

if [ ! -f "$SOURCE_DIR/docker-compose.yml" ]; then
  echo "ERRO: $SOURCE_DIR/docker-compose.yml não encontrado. Rode a partir do repo ou use --source-dir." >&2
  exit 1
fi

diagnose
info ""

if [ "$MODE" = "check" ]; then
  info "Modo --check: nada foi instalado, baixado ou alterado."
  exit 0
fi

if [ "$MODE" = "dry-run" ]; then
  info "== Plano (--dry-run, nada será escrito) =="
  info "  1. Dependências faltantes seriam oferecidas via apt com confirmação/sudo."
  info "  2. Copiaria o app de $SOURCE_DIR para $APP_DIR (sem .git/node_modules/.next/.venv/.env)."
  if [ -f "$ENV_FILE" ]; then
    info "  3. .env existente seria PRESERVADO: $ENV_FILE"
  else
    info "  3. Geraria $ENV_FILE com segredos aleatórios (chmod 600, sem exibir)."
  fi
  info "  4. Criaria ~/.config/systemd/user/droidpulse.service, ~/.local/bin/droidpulse"
  info "     e atalho de desktop; habilitar o serviço só com confirmação/--enable-service."
  info "  5. Subiria a stack com 'docker compose up -d --build' em $APP_DIR (provedor simulated)."
  info "Modo --dry-run: nada foi instalado, baixado ou alterado."
  exit 0
fi

install_deps
# Atualiza flags após possível instalação
command -v docker >/dev/null 2>&1 && HAS_DOCKER=1
docker compose version >/dev/null 2>&1 && HAS_COMPOSE=1 || true

mkdir -p "$INSTALL_DIR"
printf 'droidpulse-install\nversion=8.0.0\ninstalled_at=%s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" \
  > "$INSTALL_DIR/.droidpulse-install"

# Preserva .env existente mesmo com rsync --delete (ele já é excluído, mas
# fazemos backup defensivo antes da cópia).
ENV_BACKUP=""
if [ -f "$ENV_FILE" ]; then
  ENV_BACKUP="$(mktemp)"
  cp "$ENV_FILE" "$ENV_BACKUP"
fi
info "Copiando app para $APP_DIR …"
copy_app
if [ -n "$ENV_BACKUP" ]; then
  mkdir -p "$APP_DIR"
  cp "$ENV_BACKUP" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  rm -f "$ENV_BACKUP"
  ok ".env existente preservado (segredos e provedor mantidos)."
else
  write_env
  ok ".env local gerado com segredos aleatórios (chmod 600, valores não exibidos)."
fi

install_user_units
start_stack

info ""
info "== DroidPulse instalado =="
info "Painel:        http://localhost:3000"
info "Portal cliente: http://localhost:3000/cliente"
info "Admin:         $ADMIN_EMAIL  (senha: leia DROIDPULSE_ADMIN_PASSWORD em $ENV_FILE)"
info "Provedor:      simulated (sem Android real, sem custo) — troque no .env quando for vender"
info "Comandos:      droidpulse start | stop | status | logs | open | doctor"
info "Desinstalar:   $SCRIPT_DIR/uninstall.sh  (preserva dados por padrão)"
if [ "$BINDER_OK" -eq 0 ]; then
  warn "Farm local (redroid) NÃO está liberada neste host: falta binder no kernel (ver diagnóstico)."
fi
