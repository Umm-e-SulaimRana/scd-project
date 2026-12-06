"""Local provisional scoring with explicit evidence and confidence."""
import asyncio
import re
import os

import httpx
from pathlib import Path

from fastapi import FastAPI

from services.kb.main import tokens

app = FastAPI(title="M9 Validators")
RUBRICS = Path(__file__).resolve().parents[2] / "rubrics"


def score_dimension(dimension, estimate, evidence, reason, features):
    return {
        "dimension": dimension, "score": round(estimate * 2) / 2 if evidence else None,
        "confidence": min(0.72, 0.25 + 0.12 * len({item["url"] for item in evidence})) if evidence else 0,
        "evidence_ids": [item["evidence_id"] for item in evidence[:5]], "features": features,
        "reason": reason if evidence else "No relevant cited material. The scorer abstained.",
        "rubric_version": f"{dimension}@v1", "model": "rule-baseline",
    }


def demand(evidence):
    records = {item["url"] for item in evidence}
    return [score_dimension("demand_pain", min(4.5, 1 + len(records) * 0.5), evidence,
                            "Provisional demand signal based on relevant independent records.",
                            {"records": len(records)})]


def competition(evidence):
    competitors = [item for item in evidence if item["source"] in {"github", "npm"}]
    complaints = [item for item in evidence if item["source"] == "hackernews"]
    return [
        score_dimension("competition", max(1, 4 - len(competitors) * 0.5), competitors,
                        "Public repository matches indicate competing implementations.", {"matches": len(competitors)}),
        score_dimension("differentiation", min(4, 2 + len(complaints) * 0.5), complaints,
                        "Question posts are candidate gaps for review.", {"questions": len(complaints)}),
    ]


def feasibility(evidence, profile, effort, text):
    capacity = profile["hours_per_week"] * profile["weeks_available"] * profile["team_size"]
    ratio = effort / max(1, capacity)
    idea_terms = set(tokens(text))
    matched_skills = sorted(idea_terms & {term for skill in profile.get("skills", []) for term in tokens(skill)})
    matched_interests = sorted(idea_terms & {term for interest in profile.get("interests", []) for term in tokens(interest)})
    matched_terms = set(matched_skills) | set(matched_interests)
    return [
        score_dimension("feasibility", max(0, min(5, 5 - ratio * 2)), evidence,
                        "Estimated work divided by the student's stated capacity.", {"hours_ratio": ratio}),
        score_dimension("learning", min(5, 2.5 + len(matched_terms) * 0.5), evidence,
                        "Portfolio fit based on skills and interests shared with the idea.",
                        {"matched_skills": matched_skills, "matched_interests": matched_interests}),
    ]


def risk(evidence, text):
    signals = sorted(set(re.findall(r"\b(?:biometric|surveillance|payments|medical|passwords)\b", text.lower())))
    return [score_dimension("risk", max(1, 4 - len(signals)), evidence,
                            "Screened for privacy, safety and platform concerns.", {"signals": signals})]


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/score")
async def score(request: dict):
    evidence, text, profile, effort = (request[key] for key in ("evidence", "text", "profile", "effort"))
    batches = await asyncio.gather(
        asyncio.to_thread(demand, evidence), asyncio.to_thread(competition, evidence),
        asyncio.to_thread(feasibility, evidence, profile, effort, text), asyncio.to_thread(risk, evidence, text),
    )
    scores = [item for batch in batches for item in batch]
    endpoint = os.getenv("SCORER_URL")
    if not endpoint:
        return scores

    async def apply_model(client, baseline):
        dimension = baseline["dimension"]
        if not baseline["evidence_ids"]:
            return baseline
        try:
            response = await client.post(endpoint + "/score", json={
                "idea": text, "dimension": dimension,
                "rubric": (RUBRICS / f"{dimension}.md").read_text(),
                "evidence": evidence[:15],
            })
            response.raise_for_status()
            judgment = response.json()
            cited_ids = {item["evidence_id"] for item in evidence}
            if not set(judgment["evidence_ids"]) <= cited_ids:
                return baseline
            return {**baseline, **{key: judgment[key] for key in (
                "score", "confidence", "evidence_ids", "reason", "model"
            )}}
        except (httpx.HTTPError, ValueError, KeyError, OSError):
            return baseline

    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        return await asyncio.gather(*(apply_model(client, item) for item in scores))
