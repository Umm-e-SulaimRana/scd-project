import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.agentops.main import app


class TraceTest(unittest.TestCase):
    def test_run_trace_isolated_and_metrics_aggregate(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"TRACE_DATABASE": str(Path(directory, "trace.sqlite3"))}
        ), TestClient(app) as client:
            event = {
                "run_id": "run_one", "agent": "scout", "action": "fetch",
                "status": "ok", "cost_usd": 0.002, "latency_ms": 100,
            }
            created = client.post("/trace", json=event)
            self.assertEqual(created.status_code, 201)
            client.post("/trace", json={**event, "run_id": "run_two", "status": "error"})
            first_run = client.get("/runs/run_one/trace").json()["events"]
            self.assertEqual([item["run_id"] for item in first_run], ["run_one"])
            self.assertEqual(client.get(f"/runs/run_one/trace?after={created.json()['id']}").json(),
                             {"events": []})
            self.assertEqual(client.get("/metrics").json(), {
                "runs": 2, "events": 2, "errors": 1, "cost_usd": 0.004, "mean_latency_ms": 100,
            })
