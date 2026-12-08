"""Evaluate explicitly judged URL relevance against the live corpus."""
import argparse
import json
import os
import tempfile
from itertools import islice
from pathlib import Path
from unittest.mock import patch

from services.kb.main import Batch, Card, Search, ingest, search, stats


def evaluate(args):
    if args.snapshot:
        with args.snapshot.open(encoding="utf-8") as source:
            while lines := list(islice(source, 100)):
                ingest(Batch(cards=[Card.model_validate_json(line) for line in lines if line.strip()]))

    cases = [json.loads(line) for line in args.queries.read_text().splitlines() if line.strip()]
    if len(cases) < 20:
        raise SystemExit("Supply at least 20 reviewed queries")
    detail = []
    for case in cases:
        expected = set(case["relevant_urls"])
        if not expected:
            raise SystemExit("Every query needs a relevant URL")
        evidence = search(Search(query=case["query"], limit=5))["evidence"]
        urls = list(dict.fromkeys(item["url"] for item in evidence))
        hits = expected.intersection(urls)
        first = next((index for index, url in enumerate(urls, 1) if url in hits), 0)
        detail.append({
            "query": case["query"], "expected_urls": sorted(expected),
            "returned_urls": urls, "recall_at_5": len(hits) / len(expected),
            "reciprocal_rank_at_5": 1 / first if first else 0,
        })
    report = {
        "queries": len(detail), "corpus": stats(),
        "recall_at_5": sum(item["recall_at_5"] for item in detail) / len(detail),
        "mrr_at_5": sum(item["reciprocal_rank_at_5"] for item in detail) / len(detail), "details": detail,
    }
    print(json.dumps(report, default=str, indent=2))
    return int(report["mrr_at_5"] < args.min_mrr)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("queries", type=Path)
    cli.add_argument("--snapshot", type=Path, help="Evaluate in an isolated database loaded from this snapshot")
    cli.add_argument("--min-mrr", type=float, default=0)
    args = cli.parse_args()
    if args.snapshot:
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"KB_DATABASE": str(Path(directory, "retrieval.sqlite3"))}
        ):
            return evaluate(args)
    return evaluate(args)


if __name__ == "__main__":
    raise SystemExit(main())
