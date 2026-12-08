#!/usr/bin/env bash
set -euo pipefail
tag="${1:?supply a commit or local tag}"
docker build -t "idea-gateway:$tag" .
for service in tools kb scouts agentops; do
  docker build -f "services/$service/Dockerfile" -t "idea-$service:$tag" .
done
docker build -f jobs/ingestion/Dockerfile -t "idea-ingestion:$tag" .

for module in orchestrator analyst ideation validators verdict critic; do
  docker build --build-arg "RUNTIME_IMAGE=idea-gateway:$tag" \
    -f "services/$module/Dockerfile" -t "idea-$module:$tag" .
done
