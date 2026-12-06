"""Print previously recorded trace events in recorded order."""
import argparse
import json

from services.agentops.main import read_trace


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    args = parser.parse_args()
    cursor = 0
    while events := read_trace(args.run_id, cursor)["events"]:
        for event in events:
            print(json.dumps(event, ensure_ascii=False))
            cursor = event["id"]


if __name__ == "__main__":
    main()
