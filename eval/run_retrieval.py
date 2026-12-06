"""Run a synthetic regression gate independently of the live corpus."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.kb.main import app


def main():
    fixture = Path(__file__).with_name("retrieval_queries.jsonl")
    cases = [json.loads(line) for line in fixture.read_text().splitlines() if line.strip()]
    with tempfile.TemporaryDirectory() as directory, patch.dict(
        os.environ, {"KB_DATABASE": str(Path(directory, "eval.sqlite3"))}
    ), TestClient(app) as client:
        response = client.post("/ingest", json={"cards": [
            {
                "name": row["expected_url"].rsplit("/", 1)[-1].replace("-", " "),
                "summary": row["text"], "text": row["text"], "source": "fixture",
                "url": row["expected_url"], "published_at": "2026-01-01",
            }
            for row in cases
        ]})
        response.raise_for_status()
        ranks = []
        for row in cases:
            response = client.post("/search", json={"query": row["query"], "limit": 5})
            response.raise_for_status()
            urls = [item["url"] for item in response.json()["evidence"]]
            ranks.append(urls.index(row["expected_url"]) + 1 if row["expected_url"] in urls else 0)
    recall = sum(rank > 0 for rank in ranks) / len(cases)
    print(json.dumps({
        "dataset": "synthetic retrieval regression", "queries": len(cases), "recall_at_5": recall,
        "mrr_at_5": sum(1 / rank for rank in ranks if rank) / len(cases),
    }, indent=2))
    return int(recall < 0.95)


if __name__ == "__main__":
    raise SystemExit(main())
