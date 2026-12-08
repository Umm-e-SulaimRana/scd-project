"""Compare configured score endpoints against genuinely reviewed held-out rows."""
import argparse
import json
import statistics
import time
from pathlib import Path

import httpx


def compare(client, endpoint, rows):
    absolute_errors = []
    latencies = []
    costs = []
    valid = 0
    for row in rows:
        messages = row["messages"]
        supplied = json.loads(messages[1]["content"])
        reference = json.loads(messages[-1]["content"])
        dimension = supplied.get("dimension") or messages[0]["content"].split()[1].split("@")[0]
        started = time.perf_counter()
        try:
            response = client.post(endpoint, json={
                **supplied, "dimension": dimension, "rubric": Path(f"rubrics/{dimension}.md").read_text(),
            })
            response.raise_for_status()
            result = response.json()
            score = result["score"]
            ids = set(result["evidence_ids"])
            if score is not None and (not 0 <= score <= 5 or not ids):
                raise ValueError("Invalid score")
            if not ids <= {item["evidence_id"] for item in supplied["evidence"]}:
                raise ValueError("Unknown evidence ID")
            valid += 1
            if score is not None and reference["score"] is not None:
                absolute_errors.append(abs(score - reference["score"]))
            if "cost_usd" in result:
                costs.append(float(result["cost_usd"]))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        finally:
            latencies.append((time.perf_counter() - started) * 1000)
    return {
        "examples": len(rows), "scored_pairs": len(absolute_errors),
        "mae": statistics.mean(absolute_errors) if absolute_errors else None,
        "within_one": statistics.mean(error <= 1 for error in absolute_errors) if absolute_errors else None,
        "valid_json_rate": valid / len(rows), "median_latency_ms": statistics.median(latencies),
        "mean_reported_cost_usd": statistics.mean(costs) if costs else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("test", type=Path)
    for name in ("base", "tuned", "hosted"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.test.read_text().splitlines() if line.strip()]
    reviewed = [row for row in rows if row.get("human_reviewed")]
    if not reviewed:
        raise SystemExit("Held-out data must contain human-reviewed examples")
    with httpx.Client(timeout=120) as client:
        print(json.dumps({name: compare(client, getattr(args, name), reviewed)
                          for name in ("base", "tuned", "hosted")}, indent=2))


if __name__ == "__main__":
    main()
