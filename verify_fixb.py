# ruff: noqa: E401, E402
"""Quick proof-check for Fixes A and B. Run from the repo root:  python verify_fixb.py"""
import json, os, sys, tempfile, time

sys.path.insert(0, os.getcwd())
tmp = tempfile.mkdtemp()
os.environ.update(KB_DATABASE=tmp + "/kb.sqlite3", APP_DATABASE=tmp + "/app.sqlite3",
                  TRACE_DATABASE=tmp + "/trace.sqlite3")
from fastapi.testclient import TestClient
from services.gateway.main import app
from services.kb.main import Batch, Card, ingest

cards = [json.loads(line) for line in open("data/live-cards.jsonl", encoding="utf-8")]
for i in range(0, len(cards), 200):
    ingest(Batch(cards=[Card(**{k: v for k, v in c.items() if k != "id"}) for c in cards[i:i + 200]]))
print(f"Loaded {len(cards)} cards into a temporary database.\n")

with TestClient(app) as c:
    acct = {"email": "check@example.com", "password": "password123"}
    c.post("/auth/register", json=acct)
    c.post("/auth/login", json=acct)
    c.put("/profile", json={"goal": "course_project", "hours_per_week": 8, "weeks_available": 8,
                            "team_size": 1, "interests": ["education"], "skills": ["python"]})

    def run(text, kind="validate", effort=24):
        run_id = c.post(f"/runs/{kind}", json={"text": text, "effort": effort}).json()["run_id"]
        for _ in range(2400):
            s = c.get(f"/runs/{run_id}").json()
            if s["status"] in ("completed", "failed"):
                return s
            time.sleep(0.05)
        raise SystemExit("Timed out waiting for the run")

    print("=== FIX A: gates and relevance ===")
    for text in ["Zqvra crystal ladder calibrator",
                 "Xylophone quantum banana spreadsheet for goat farmers",
                 "A2a-gateway – Rust A2A v1.0 and MCP 2.0 gateway",
                 "Build an app to store user passwords in a spreadsheet",
                 "Rust gateway for A2A and MCP protocols"]:
        s = run(text)
        v = s["result"]["ideas"][0]["verdict"] if s["status"] == "completed" else {"verdict": "RUN FAILED"}
        print(f"- {text[:55]:55} -> {v['verdict']}  | {str(v.get('reason', ''))[:70]}")

    print("\n=== FIX B1: challenge must NOT lower a score for a pasted quote ===")
    s = run("Rust gateway for A2A and MCP protocols")
    idea = s["result"]["ideas"][0]
    iid, verdict = idea["id"], idea["verdict"]
    if not verdict.get("evidence"):
        print("No evidence on this idea, cannot test.")
    else:
        ev = verdict["evidence"][0]
        excerpt = " ".join(ev["quote"].split()[:4])
        dim = next(x["dimension"] for x in verdict["scores"] if ev["evidence_id"] in x["evidence_ids"])
        before = next(x["score"] for x in verdict["scores"] if x["dimension"] == dim)
        resp = c.post(f"/ideas/{iid}/challenge",
                      json={"dimension": dim, "evidence_id": ev["evidence_id"], "excerpt": excerpt})
        latest = c.get(f"/ideas/{iid}/versions").json()[0]["verdict"]
        after = next(x["score"] for x in latest["scores"] if x["dimension"] == dim)
        print(f"Pasted excerpt: {excerpt!r} on {dim}")
        print(f"HTTP {resp.status_code}; reply: {json.dumps(resp.json())[:200]}")
        print(f"Score before: {before}  after: {after}  ->",
              "PASS (unchanged)" if before == after else "FAIL (score changed)")

    print("\n=== FIX B2: Discover on 'education tools' ===")
    s = run("education tools", kind="discover")
    if s["status"] != "completed":
        print("Discover run failed:", s)
    else:
        ideas = s["result"]["ideas"]
        print(f"{len(ideas)} idea(s) survived")
        for i in ideas:
            print(f"\nIDEA: {i['title'][:100]}\n  verdict: {i['verdict']['verdict']}")
            for step in i.get("debate", []):
                print("  debate:", json.dumps(step)[:220])
        if not ideas:
            print("(No ideas survived. Check that is reasonable, and that a debate transcript is still shown.)")
        print("\nTop-level keys in result:", list(s["result"].keys()))
