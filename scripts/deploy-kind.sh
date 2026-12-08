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
# Restore the checked-in public corpus through the normal ingestion API.
kubectl -n idea-gonogo delete job seed-public-corpus --ignore-not-found
sed "s/:local$/:$tag/" k8s/jobs/seed-public-corpus.yaml | kubectl -n idea-gonogo apply -f -
kubectl -n idea-gonogo wait --for=condition=complete job/seed-public-corpus --timeout=180s
kubectl -n idea-gonogo logs job/seed-public-corpus
kubectl -n idea-gonogo get pods
kubectl -n idea-gonogo exec deployment/gateway -- python scripts/smoke.py http://127.0.0.1:8000
