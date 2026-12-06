"""Refresh the knowledge base through M4 and fail when any source fails."""
import argparse
import json
import os

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("queries", nargs="+")
    parser.add_argument("--pages", type=int, default=2)
    parser.add_argument("--hn-items", type=int, default=20)
    args = parser.parse_args()
    failed = False
    with httpx.Client(timeout=600, trust_env=False) as client:
        scout_url = os.getenv("SCOUTS_URL", "http://localhost:8004")
        for index, query in enumerate(args.queries):
            response = client.post(
                f"{scout_url}/scout",
                json={"query": query, "pages": args.pages, "hn_items": args.hn_items if not index else 0},
            )
            response.raise_for_status()
            result = response.json()
            print(json.dumps({"query": query, **result}), flush=True)
            failed |= bool(result["errors"])
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
