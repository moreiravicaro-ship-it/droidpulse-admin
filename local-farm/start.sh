#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
ensure_env; require_docker; check_binder || true
docker compose up -d --build
docker compose ps
echo "Farm local no ar (outbound-only). Status: ./status.sh | Logs: ./logs.sh"
