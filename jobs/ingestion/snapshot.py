"""Export the current KB to JSONL. Replay a snapshot through the ingestion API."""
import argparse
import json
import os
from itertools import islice
from pathlib import Path

import httpx


def export(client, base, path):
    temporary = path.with_suffix(path.suffix + ".tmp")
    offset = 0
    with temporary.open("w", encoding="utf-8") as output:
        while True:
            response = client.get(f"{base}/cards", params={"offset": offset, "limit": 100})
            response.raise_for_status()
            cards = response.json()["cards"]
            if not cards:
                break
            for card in cards:
                card.pop("embedding", None)
                output.write(json.dumps(card, ensure_ascii=False) + "\n")
            offset += len(cards)
    temporary.replace(path)
    return offset


def restore(client, base, path):
    inserted = 0
    with path.open(encoding="utf-8") as source:
        while lines := list(islice(source, 100)):
            batch = [json.loads(line) for line in lines if line.strip()]
            response = client.post(f"{base}/ingest", json={"cards": batch})
            response.raise_for_status()
            inserted += response.json()["inserted"]
    return inserted


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["export", "restore"])
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    base = os.getenv("KB_URL", "http://localhost:8006")
    action = export if args.action == "export" else restore
    with httpx.Client(timeout=30, trust_env=False) as client:
        print(json.dumps({"action": args.action, "cards": action(client, base, args.snapshot)}))


if __name__ == "__main__":
    main()
