#!/usr/bin/env bash
set -euo pipefail
tag="${1:?supply the image tag}"
cluster="${KIND_CLUSTER_NAME:-kind}"
for module in gateway tools kb scouts agentops ingestion orchestrator analyst ideation validators verdict critic; do
  kind load docker-image "idea-$module:$tag" --name "$cluster"
done
kubectl create namespace idea-gonogo --dry-run=client -o yaml | kubectl apply -f -
kubectl kustomize k8s/solo | sed "s/:local$/:$tag/" | kubectl -n idea-gonogo apply -f -
for service in gateway tools kb scouts agentops orchestrator analyst ideation validators verdict critic; do
  kubectl -n idea-gonogo rollout status "deployment/$service" --timeout=180s
done
kubectl -n idea-gonogo get pods
kubectl -n idea-gonogo exec deployment/gateway -- python -c 'from urllib.request import urlopen; print(urlopen("http://localhost:8000/ready", timeout=5).read().decode())'
