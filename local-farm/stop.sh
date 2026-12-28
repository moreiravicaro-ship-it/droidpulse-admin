#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_docker
docker compose down
echo "Parado. Volumes (Androids e token do agente) preservados."
