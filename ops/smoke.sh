#!/bin/sh
# Smoke pós-deploy/cutover. URLs vêm do ambiente; nenhum segredo é impresso.
set -eu
: "${DROIDPULSE_PUBLIC_API_URL:?defina DROIDPULSE_PUBLIC_API_URL}"
: "${DROIDPULSE_PUBLIC_APP_URL:?defina DROIDPULSE_PUBLIC_APP_URL}"
curl --fail --silent --show-error "$DROIDPULSE_PUBLIC_API_URL/health" >/dev/null
curl --fail --silent --show-error "$DROIDPULSE_PUBLIC_API_URL/ready" >/dev/null
curl --fail --silent --show-error "$DROIDPULSE_PUBLIC_APP_URL/api/health" >/dev/null
curl --fail --silent --show-error "$DROIDPULSE_PUBLIC_APP_URL/api-proxy/health" >/dev/null
echo '{"status":"ok","checks":["api-health","api-ready","frontend-health","frontend-api-proxy"]}'
