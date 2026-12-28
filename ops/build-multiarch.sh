#!/bin/sh
# Build opcional amd64+arm64. Sem --push, apenas valida/gera cache local.
# Uso: IMAGE_PREFIX=registry.example.com/droidpulse TAG=8.3.0 ./ops/build-multiarch.sh [--push]
set -eu
: "${IMAGE_PREFIX:?defina IMAGE_PREFIX sem segredo}"
tag="${TAG:-local}"
push=""
[ "${1:-}" = "--push" ] && push="--push"
docker buildx build --platform linux/amd64,linux/arm64 -f backend/Dockerfile \
  -t "$IMAGE_PREFIX-api:$tag" $push backend
docker buildx build --platform linux/amd64,linux/arm64 -f Dockerfile \
  --target production --build-arg NEXT_PUBLIC_API_URL=/api-proxy \
  -t "$IMAGE_PREFIX-frontend:$tag" $push .
