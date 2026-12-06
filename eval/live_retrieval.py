"""Evaluate explicitly judged URL relevance against the live corpus."""
import argparse
import json
from pathlib import Path

from services.kb.main import Search, search, stats


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("queries", type=Path)
    args = cli.parse_args()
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
    print(json.dumps({
        "queries": len(detail), "corpus": stats(),
        "recall_at_5": sum(item["recall_at_5"] for item in detail) / len(detail),
        "mrr_at_5": sum(item["reciprocal_rank_at_5"] for item in detail) / len(detail), "details": detail,
    }, default=str, indent=2))


if __name__ == "__main__":
    main()
