"""Validate reviewed label records and split by idea ID."""
import argparse
import json
import random
from pathlib import Path

from services.verdict.main import DIMENSIONS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("labels", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.labels.read_text().splitlines() if line.strip()]
    ideas = sorted({row["idea_id"] for row in rows})
    if len(rows) < 300 or sum(bool(row.get("human_reviewed")) for row in rows) < 60 or len(ideas) < 5:
        raise SystemExit("Require 300 labels, 60 human-reviewed labels and at least five distinct ideas")
    if {row["dimension"] for row in rows} != set(DIMENSIONS):
        raise SystemExit("Labels must cover all six rubric dimensions")
    # Reserve all ideas with reviewed examples for evaluation.
    held_out = {row["idea_id"] for row in rows if row.get("human_reviewed")}
    remaining = sorted(set(ideas) - held_out)
    if not remaining:
        raise SystemExit("Require training ideas separate from the human-reviewed evaluation ideas")
    random.Random(4032).shuffle(remaining)
    additional = min(max(0, len(ideas) // 5 - len(held_out)), len(remaining) - 1)
    held_out.update(remaining[:additional])
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "train.jsonl").open("w") as train, (args.output / "test.jsonl").open("w") as test:
        for row in rows:
            target = row["target"]
            score = target["score"]
            if score is not None and (not 0 <= score <= 5 or score * 2 % 1 or not target["evidence_ids"]):
                raise SystemExit("Scored labels require half-point scores and evidence citations")
            if not set(target["evidence_ids"]) <= {item["evidence_id"] for item in row["evidence"]}:
                raise SystemExit("Label cites unavailable evidence")
            document = {"idea_id": row["idea_id"], "human_reviewed": bool(row.get("human_reviewed")), "messages": [
                {"role": "system", "content": f"Apply {row['dimension']}@v1. Return JSON with citations."},
                {"role": "user", "content": json.dumps({"idea": row["idea"], "evidence": row["evidence"]})},
                {"role": "assistant", "content": json.dumps(target)},
            ]}
            output = test if row["idea_id"] in held_out else train
            output.write(json.dumps(document) + "\n")


if __name__ == "__main__":
    main()
