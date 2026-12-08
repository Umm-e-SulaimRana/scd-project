"""Compare workflow verdicts with an independently reviewed idea set."""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from services.orchestrator.main import validate

VERDICTS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT EVIDENCE")


async def evaluate(cases):
    matrix = {actual: dict.fromkeys(VERDICTS, 0) for actual in VERDICTS}
    details = []
    for case in cases:
        run = {"id": uuid4().hex, "profile": case["profile"], "events": []}
        result = (await validate(run, case["idea"], case["effort_hours"]))["verdict"]
        expected = case["human_verdict"]
        observed = result["verdict"]
        if observed == "INSUFFICIENT_EVIDENCE":
            observed = "INSUFFICIENT EVIDENCE"
        matrix[expected][observed] += 1
        details.append({"id": case["id"], "expected": expected, "observed": observed,
                        "score": result["score"], "config_version": result["config_version"]})
    return {
        "count": len(cases),
        "agreement": sum(matrix[value][value] for value in VERDICTS) / len(cases),
        "false_go_on_no_go": matrix["NO-GO"]["GO"],
        "confusion_matrix": matrix,
        "results": details,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.labels.read_text().splitlines() if line.strip()]
    if not cases or any(not case.get("reviewer") or case.get("human_verdict") not in VERDICTS for case in cases):
        parser.error("Every case needs a reviewer and a valid human verdict")
    if len({case["id"] for case in cases}) != len(cases):
        parser.error("Case IDs must be unique")
    result = asyncio.run(evaluate(cases))
    print(json.dumps(result, indent=2))
    if args.baseline:
        baseline = json.loads(args.baseline.read_text())
        if [(r["id"], r["expected"]) for r in result["results"]] != [
            (r["id"], r["expected"]) for r in baseline["results"]
        ]:
            parser.error("Baseline must use the same labelled cases in the same order")
        return int(result["agreement"] < baseline["agreement"]
                   or result["false_go_on_no_go"] > baseline["false_go_on_no_go"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
