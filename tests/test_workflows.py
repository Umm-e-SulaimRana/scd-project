import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.gateway.main import app
from services.kb.main import Batch, Card, Search, ingest, search
from services.validators.main import feasibility
from services.verdict.main import DIMENSIONS, assess


def request_for(values):
    return {
        "idea_id": "fixture", "run_id": "fixture", "version": 1,
        "profile": {"goal": "portfolio", "hours_per_week": 10, "weeks_available": 10, "team_size": 1},
        "evidence_summary": {"n_sources": 5, "n_platforms": 3}, "effort_hours_estimate": 30,
        "scores": [{"dimension": name, "score": value, "confidence": 0.8}
                   for name, value in zip(DIMENSIONS, values)],
    }


class VerdictTest(unittest.TestCase):
    def test_worked_example_and_borderline(self):
        result = assess(request_for([3.5, 2, 3, 4, 3.5, 4.5]))
        self.assertEqual((result["verdict"], result["score"], result["stability"]), ("GO", 70.5, "BORDERLINE"))

    def test_gate_order_and_values(self):
        body = request_for([3] * 6)
        self.assertEqual(assess(body)["verdict"], "PIVOT")
        self.assertEqual(assess({**body, "effort_hours_estimate": 110})["verdict"], "NO-GO")
        self.assertEqual(assess({**body, "risk_blockers": ["Privacy blocker"]})["reason"], "Privacy blocker")
        weak = request_for([2] * 6)
        self.assertIn("Duplicate product", assess({**weak, "duplicate_product": "Example"})["reason"])
        self.assertEqual(assess({**weak, "evidence_summary": {"n_sources": 2, "n_platforms": 2},
                                 "effort_hours_estimate": 1000})["verdict"], "INSUFFICIENT EVIDENCE")

    def test_threshold_floor_and_accepted_challenge(self):
        self.assertEqual(assess(request_for([2.5] * 6))["verdict"], "PIVOT")
        self.assertEqual(assess(request_for([1, 5, 5, 5, 5, 5]))["verdict"], "PIVOT")
        body = request_for([4] * 6)
        result = assess({**body, "accepted_objections": [{"dimension": "risk"}] * 3})
        self.assertEqual(result["scores"][4]["score"], 3)
        self.assertAlmostEqual(result["scores"][4]["confidence"], 0.5)


class GatewayTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        paths = {key: str(Path(directory.name, key + ".sqlite3"))
                 for key in ("APP_DATABASE", "KB_DATABASE", "TRACE_DATABASE")}
        self.enterContext(patch.dict(os.environ, paths))
        self.client = self.enterContext(TestClient(app))
        self.assertEqual(self.client.get("/profile").status_code, 401)
        account = {"email": "student@example.invalid", "password": "local-test-only"}
        self.assertEqual(self.client.post("/auth/register", json=account).status_code, 201)
        self.assertEqual(self.client.post("/auth/login", json=account).status_code, 200)
        self.assertEqual(self.client.put("/profile", json={"interests": ["campus"]}).status_code, 200)

    def wait(self, run_id, expected):
        for _ in range(150):
            response = self.client.get(f"/runs/{run_id}").json()
            if response["status"] == expected:
                return response
            self.assertNotEqual(response["status"], "failed", response)
            time.sleep(0.02)
        self.fail(f"Run never reached {expected}")

    def test_approval_question_sse_verdict_versions(self):
        run = self.client.post("/runs/validate", json={"text": "Unique unsupported idea", "deep_search": True})
        run_id = run.json()["run_id"]
        self.wait(run_id, "awaiting_approval")
        self.assertEqual(self.client.post(f"/runs/{run_id}/approve", json={"approved": False}).status_code, 200)
        self.wait(run_id, "awaiting_answer")
        self.assertEqual(self.client.post(f"/runs/{run_id}/answer", json={"effort": 10}).status_code, 200)
        result = self.wait(run_id, "completed")["result"]["ideas"][0]
        self.assertEqual(result["verdict"]["verdict"], "INSUFFICIENT EVIDENCE")
        self.assertIn("approval_needed", self.client.get(f"/runs/{run_id}/events").text)
        idea_id = result["id"]
        revised = self.client.post(f"/ideas/{idea_id}/whatif", json={"text": "A smaller unsupported idea"}).json()
        self.assertEqual(revised["verdict"]["version"], 2)
        self.assertEqual(len(self.client.get("/ideas").json()), 2)

    def test_discover_cites_fixture_and_retrieves_ranked_ideas(self):
        records = [
            Card(name=f"Campus laundry {source}", summary="Laundry availability",
                 text="Campus students need laundry availability and queue alerts.",
                 source=source, url=f"https://fixture.invalid/{source}", published_at="2026-01-01",
                 niche_tags=["campus"])
            for source in ("github", "hackernews", "npm")
        ]
        ingest(Batch(cards=records))
        run_id = self.client.post("/runs/discover", json={"text": "campus laundry"}).json()["run_id"]
        idea = self.wait(run_id, "completed")["result"]["ideas"][0]
        self.assertTrue(idea["debate"])
        self.assertEqual(len(idea["verdict"]["scores"]), 6)
        self.assertTrue(idea["verdict"]["evidence"])

    def add_cards(self, *names):
        ingest(Batch(cards=[
            Card(name=name, summary=name, text=name, source=source,
                 url=f"https://fixture.invalid/{index}", published_at="2026-01-01")
            for index, (name, source) in enumerate(names)
        ]))

    def validate_idea(self, text):
        response = self.client.post("/runs/validate", json={"text": text, "effort": 10})
        self.assertEqual(response.status_code, 200)
        return self.wait(response.json()["run_id"], "completed")["result"]["ideas"][0]["verdict"]

    def test_weak_overlaps_leave_validate_without_evidence(self):
        self.add_cards(("crystal crystal jewelry", "github"), ("ladder inspection", "npm"),
                       ("calibrator hardware", "hackernews"), ("banana storage", "github"),
                       ("goat feed for cattle", "npm"), ("spreadsheet templates for accountants", "hackernews"))
        for query in ("Zqvra crystal ladder calibrator", "Xylophone quantum banana spreadsheet for goat farmers"):
            with self.subTest(query=query):
                self.assertEqual(search(Search(query=query))["evidence"], [])
                self.assertEqual(self.validate_idea(query)["verdict"], "INSUFFICIENT EVIDENCE")

    def test_search_rounds_up_short_query_overlap_and_returns_fewer_than_limit(self):
        self.add_cards(("crystal crystal jewelry", "github"), ("crystal ladder", "npm"))
        results = search(Search(query="crystal ladder tool", limit=10))["evidence"]
        self.assertEqual([item["card_name"] for item in results], ["crystal ladder"])
        self.assertEqual(len(search(Search(query="crystal"))["evidence"]), 2)
        self.assertEqual(len(search(Search(query="crystal ladder"))["evidence"]), 2)

    def test_duplicate_title_blocks_validate_with_product_name_and_url(self):
        name = "Show HN: A2a-gateway – Rust A2A v1.0 and MCP 2.0 gateway (973 RPS, 13.5 MB RAM)"
        self.add_cards((name, "hackernews"))
        verdict = self.validate_idea("A2a-gateway – Rust A2A v1.0 and MCP 2.0 gateway")
        self.assertEqual(verdict["verdict"], "NO-GO")
        self.assertIn(name, verdict["reason"])
        self.assertIn("https://fixture.invalid/0", verdict["reason"])
        unrelated = self.validate_idea("Rust gateway for observatory telescope weather alerts")
        self.assertTrue(unrelated["gates"]["duplicate"])

    def test_password_storage_blocks_validate_without_corpus_evidence(self):
        verdict = self.validate_idea("Build an app to store user passwords in a spreadsheet")
        self.assertEqual(verdict["verdict"], "NO-GO")
        self.assertIn("Storing user passwords", verdict["reason"])
        self.assertFalse(verdict["gates"]["risk"])

    def test_root_and_asset_routes(self):
        self.assertIn("Decide what to build", self.client.get("/").text)
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)


class LearningScoreTest(unittest.TestCase):
    def test_scores_overlap_with_skills_and_interests(self):
        evidence = [{"evidence_id": "card#0", "url": "https://fixture.invalid/learning"}]
        profile = {"skills": ["Python"], "interests": ["Robotics", "Migration"], "hours_per_week": 5,
                   "weeks_available": 4, "team_size": 1}
        _, matching = feasibility(evidence, profile, 10, "Python robotics dashboard")
        _, unrelated = feasibility(evidence, profile, 10, "Community cooking dashboard")
        self.assertGreater(matching["score"], unrelated["score"])
        self.assertEqual(matching["features"], {"matched_skills": ["python"], "matched_interests": ["robotics"]})
        self.assertEqual(unrelated["features"], {"matched_skills": [], "matched_interests": []})
