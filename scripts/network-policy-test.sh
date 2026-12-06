#!/usr/bin/env bash
set -euo pipefail
namespace="${1:-idea-gonogo}"
kubectl -n "$namespace" exec deployment/gateway -- python -c '
import httpx
try:
    httpx.get("https://api.github.com", timeout=5, trust_env=False)
except httpx.TransportError as exc:
    print("Gateway egress blocked:", type(exc).__name__)
else:
    raise SystemExit("Gateway unexpectedly reached the internet")
'
kubectl -n "$namespace" exec deployment/tools -- python -c '
import httpx
with httpx.Client(timeout=30, trust_env=False) as client:
    response = client.post("http://localhost:8000/fetch",
                           json={"url":"https://api.github.com/repos/python/cpython"})
    response.raise_for_status()
    assert response.json()["body"]["full_name"] == "python/cpython"
    print("Tool layer external HTTPS succeeded")
'
