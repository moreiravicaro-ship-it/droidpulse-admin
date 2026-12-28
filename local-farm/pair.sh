#!/usr/bin/env bash
# Pareia este PC com a API na nuvem usando código de uso único do admin.
# Uso: ./pair.sh dp-pair-...
set -euo pipefail
source "$(dirname "$0")/common.sh"
[ $# -ge 1 ] || die "Uso: ./pair.sh <código-de-pareamento>"
ensure_env; require_docker
docker compose build agent
# O código vai por argumento do container e não é gravado em arquivo/log.
docker compose run --rm agent pair --code "$1"
echo "Pareado. Agora rode ./start.sh"
