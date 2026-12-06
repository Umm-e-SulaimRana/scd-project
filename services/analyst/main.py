"""Approximate niche coverage, monthly counts and evidence-led gaps."""
from collections import Counter, defaultdict

from fastapi import FastAPI

app = FastAPI(title="M7 Niche Analyst")


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/analyse")
def analyse(request: dict):
    timelines = defaultdict(Counter)
    for card in request["cards"]:
        for tag in card["niche_tags"] or ["untagged"]:
            timelines[tag][str(card["published_at"])[:7]] += 1
    niches = []
    for name, timeline in timelines.items():
        series = sorted(timeline.items())
        counts = [count for _, count in series]
        trend = "flat"
        if len(counts) >= 2 and counts[-1] > counts[-2] * 1.25:
            trend = "rising"
        elif len(counts) >= 2 and counts[-1] < counts[-2] * 0.75:
            trend = "declining"
        niches.append({"name": name, "monthly_counts": dict(series), "trend": trend, "count": sum(counts)})
    niches.sort(key=lambda row: (-row["count"], row["name"]))
    gaps = [
        item for item in request["evidence"]
        if item["source"] == "hackernews" or any(
            word in item["quote"].casefold() for word in ("pain", "problem", "manual", "difficult", "without")
        )
    ]
    return {"niches": niches, "gaps": gaps[:5]}
