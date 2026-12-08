"""Deterministic verdict, sensitivity analysis and smallest score changes."""
import json
import os
from itertools import product
from pathlib import Path

from fastapi import FastAPI

app = FastAPI(title="M11 Verdict")
DIMENSIONS = ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "verdict.json"
BUNDLED_CONFIG = Path(__file__).with_name("verdict.json")


def load_config():
    override = os.getenv("VERDICT_CONFIG_PATH")
    path = Path(override) if override else DEFAULT_CONFIG if DEFAULT_CONFIG.exists() else BUNDLED_CONFIG
    return json.loads(path.read_text(encoding="utf-8"))


def decide(scores, weights, thresholds):
    total = sum(weight * score for weight, score in zip(weights, scores)) / 5
    if total < thresholds["T_no"]:
        return "NO-GO", total
    if total < thresholds["T_go"] or min(scores[:5]) < thresholds["floor"]:
        return "PIVOT", total
    return "GO", total


def assess(request):
    config = load_config()
    thresholds = config["thresholds"]
    evidence_floor = config["evidence_floor"]
    dimensions = {item["dimension"]: item.copy() for item in request["scores"]}
    evidence_ids = {item["evidence_id"] for item in request.get("evidence", [])}
    for name, score in dimensions.items():
        objections = {
            item["evidence_id"] for item in request.get("accepted_objections", [])
            if item["dimension"] == name and item.get("agent") == "Skeptic"
            and item.get("verified") is True and item.get("evidence_id") in evidence_ids
        }
        if score["score"] is not None and objections:
            count = min(2, len(objections))
            score["score"] = max(0, score["score"] - count * 0.5)
            score["confidence"] = max(0, score["confidence"] - count * 0.1)
    scores = [dimensions[name] for name in DIMENSIONS]
    values = [item["score"] for item in scores]
    profile = request["profile"]
    hours = profile["hours_per_week"] * profile["weeks_available"] * profile["team_size"]
    weights = config["weights"][profile["goal"]]
    summary = request["evidence_summary"]
    confidence = 0.7 * sum(item["confidence"] for item in scores) / 6 + 0.3 * min(1, summary["n_sources"] / 5)
    gates = {
        "evidence": all(summary[key] >= count for key, count in evidence_floor.items()),
        "feasibility": request["effort_hours_estimate"] <= hours,
        "risk": not request.get("risk_blockers"),
        "duplicate": not request.get("duplicate_product") or (
            not request.get("direct_duplicate") and values[2] is not None and values[2] >= 3
        ),
    }
    result = {
        "idea_id": request["idea_id"], "run_id": request["run_id"], "version": request["version"],
        "config_version": config["version"], "gates": gates, "scores": scores, "weights": dict(zip(DIMENSIONS, weights)),
        "confidence": round(confidence, 4), "stability": "STABLE", "flips": [],
        "score": None, "what_would_make_go": [], "weakest_dimension": None,
        "evidence": request.get("evidence", []), "thresholds": thresholds,
    }
    if not gates["risk"]:
        return {**result, "verdict": "NO-GO", "reason": ", ".join(request["risk_blockers"])}
    if not gates["duplicate"]:
        return {**result, "verdict": "NO-GO", "reason": f"Duplicate product: {request['duplicate_product']}"}
    if not gates["evidence"]:
        return {**result, "verdict": "INSUFFICIENT EVIDENCE", "reason": (
            f"Need {evidence_floor['n_sources']} independent sources "
            f"across {evidence_floor['n_platforms']} platforms."
        )}
    if not gates["feasibility"]:
        gap = request["effort_hours_estimate"] - hours
        return {**result, "verdict": "NO-GO", "reason": f"Estimated work exceeds capacity by {gap:g} hours."}
    if confidence < 0.5 or None in values:
        return {**result, "verdict": "INSUFFICIENT EVIDENCE", "reason": "Confidence is below 0.5 or a scorer abstained."}
    verdict, total = decide(values, weights, thresholds)
    weakest = values.index(min(values))
    least_confident = min(range(6), key=lambda i: scores[i]["confidence"])
    flips = []
    for index, direction in product(range(6), (-1, 1)):
        delta = weights[index] * 0.2 * direction
        adjusted = [
            weight + delta if i == index else weight - delta * weight / (100 - weights[index])
            for i, weight in enumerate(weights)
        ]
        other, _ = decide(values, adjusted, thresholds)
        if other != verdict:
            flips.append({"dimension": DIMENSIONS[index], "weight_change_percent": direction * 20, "verdict": other})
    for direction in (-1, 1):
        changed = values.copy()
        changed[least_confident] = min(5, max(0, changed[least_confident] + direction))
        other, _ = decide(changed, weights, thresholds)
        if other != verdict:
            flips.append({"dimension": DIMENSIONS[least_confident], "score_change": direction, "verdict": other})
    changes = []
    if verdict != "GO":
        for index, value in enumerate(values):
            for step in range(1, 11):
                target = value + step / 2
                if target > 5:
                    break
                modified = values.copy()
                modified[index] = target
                other, new_total = decide(modified, weights, thresholds)
                if other == "GO":
                    changes.append({
                        "dimension": DIMENSIONS[index], "target": target, "increase": step / 2,
                        "change": f"Raise {DIMENSIONS[index].replace('_', ' ')} to {target:g} with new evidence.",
                        "new_score": round(new_total, 2), "new_verdict": other,
                    })
                    break
    changes.sort(key=lambda change: (change["increase"], -change["new_score"]))
    return {
        **result, "verdict": verdict, "score": round(total, 2),
        "reason": f"Weakest dimension is {DIMENSIONS[weakest].replace('_', ' ')}.",
        "weakest_dimension": DIMENSIONS[weakest], "stability": "BORDERLINE" if flips else "STABLE",
        "flips": flips, "what_would_make_go": changes,
    }


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/verdict")
@app.post("/whatif")
def verdict(request: dict):
    return assess(request)
