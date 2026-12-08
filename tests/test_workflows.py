import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.gateway import store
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
    def test_config_changes_threshold_and_gate_outputs(self):
        config = json.loads((Path(__file__).parents[1] / "config/verdict.json").read_text())
        body = request_for([4] * 6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "verdict.json"
            path.write_text(json.dumps(config))
            with patch.dict(os.environ, {"VERDICT_CONFIG_PATH": str(path)}):
                original = assess(body)
                self.assertEqual(original["verdict"], "GO")
                config["version"] = "test-stricter"
                config["thresholds"]["T_go"] = 90
                path.write_text(json.dumps(config))
                updated = assess(body)
                self.assertEqual(updated["verdict"], "PIVOT")
                self.assertEqual(updated["config_version"], "test-stricter")
                config["evidence_floor"]["n_sources"] = 6
                path.write_text(json.dumps(config))
                insufficient = assess(body)
                self.assertEqual(insufficient["verdict"], "INSUFFICIENT EVIDENCE")
                self.assertEqual(insufficient["config_version"], "test-stricter")
                self.assertIn("6 independent sources", insufficient["reason"])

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

    def test_threshold_floor_and_verified_skeptic_penalty(self):
        self.assertEqual(assess(request_for([2.5] * 6))["verdict"], "PIVOT")
        self.assertEqual(assess(request_for([1, 5, 5, 5, 5, 5]))["verdict"], "PIVOT")
        body = request_for([4] * 6)
        verified = {"dimension": "risk", "agent": "Skeptic", "verified": True, "evidence_id": "card#c0"}
        result = assess({**body, "evidence": [{"evidence_id": "card#c0"}], "accepted_objections": [
            verified, verified, {**verified, "evidence_id": "unknown"},
            {**verified, "agent": "User"}, {**verified, "verified": False},
        ]})
        self.assertEqual(result["scores"][4]["score"], 3.5)
        self.assertAlmostEqual(result["scores"][4]["confidence"], 0.7)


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

    def seed_challenge(self, quotes):
        request = request_for([4] * 6)
        evidence = [
            {"evidence_id": f"card-{index}#c0", "quote": quote, "source": "github",
             "url": f"https://fixture.invalid/{index}"}
            for index, quote in enumerate(quotes)
        ]
        request["evidence"] = evidence
        for score in request["scores"]:
            score["evidence_ids"] = []
        request["scores"][4]["evidence_ids"] = [item["evidence_id"] for item in evidence]
        store.save_ideas("student@example.invalid", [{
            "id": "fixture", "text": "Campus laundry dashboard", "request": request,
            "verdict": assess(request),
        }])
        return evidence

    def test_challenge_defends_relevant_citation_without_penalty_or_revision(self):
        evidence = self.seed_challenge(["Students need campus laundry alerts."])
        response = self.client.post("/ideas/fixture/challenge", json={
            "dimension": "risk", "evidence_id": evidence[0]["evidence_id"], "excerpt": evidence[0]["quote"],
        })
        result = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(result["status"], "defended")
        self.assertEqual(result["idea"]["verdict"]["scores"][4]["score"], 4)
        self.assertEqual(len(self.client.get("/ideas/fixture/versions").json()), 1)

    def test_challenge_removes_unsupported_citation_and_recalculates(self):
        evidence = self.seed_challenge(["An irrigation controller for gardens."])
        result = self.client.post("/ideas/fixture/challenge", json={
            "dimension": "risk", "evidence_id": evidence[0]["evidence_id"], "excerpt": evidence[0]["quote"],
        }).json()
        self.assertEqual(result["status"], "revised")
        self.assertEqual(result["removed_ids"], [evidence[0]["evidence_id"]])
        self.assertEqual(result["idea"]["verdict"]["version"], 2)
        self.assertEqual(result["idea"]["verdict"]["evidence"], [])
        self.assertIsNone(result["idea"]["verdict"]["scores"][4]["score"])
        self.assertEqual(result["idea"]["verdict"]["verdict"], "INSUFFICIENT EVIDENCE")

    def test_discover_caps_debate_and_drops_verified_duplicates_and_covered_gaps(self):
        self.add_cards(("Campus laundry timer", "github"), ("Library book alerts", "npm"),
                       ("Robotics club calendar", "hackernews"))
        proposals = [
            {"title": title, "text": text, "focus": focus, "summary": text, "evidence_ids": ["gap#c0"]}
            for title, text, focus in [
                ("Campus laundry timer", "Campus laundry timer", "Campus laundry timer"),
                ("Library announcements assistant", "Share library book alerts with student clubs",
                 "Library book alerts"),
                ("Robotics calendar", "Robotics club calendar for volunteer event planning", "Robotics"),
                ("Fourth proposal", "Fourth proposal", "Fourth proposal"),
            ]
        ]
        with patch("services.orchestrator.main.propose", return_value={"ideas": proposals}):
            response = self.client.post("/runs/discover", json={"text": "campus laundry"})
            result = self.wait(response.json()["run_id"], "completed")["result"]
        self.assertEqual([item["title"] for item in result["ideas"]], ["Robotics calendar"])
        self.assertEqual({row["round"] for row in result["debate"]}, {1, 2, 3})
        for number, action in [(1, "dropped_duplicate"), (2, "defeated")]:
            events = [entry for entry in result["debate"] if entry["round"] == number]
            verified = next(entry for entry in events if entry.get("action") == "verified")
            objection = next(entry for entry in events if entry.get("action") == "objection")
            self.assertEqual(verified["evidence_id"], objection["evidence_id"])
            self.assertTrue(any(entry.get("action") == action for entry in events))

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
