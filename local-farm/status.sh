#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
ensure_env; require_docker
docker compose ps
echo "--- agente (sem segredos) ---"
docker compose run --rm agent status || true
echo "Portas publicadas (deve estar vazio):"
docker compose ps --format '{{.Service}} {{.Ports}}' | grep -v ' $' || echo "  nenhuma"
