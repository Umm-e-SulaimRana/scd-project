"""Evidence-derived project concepts and bounded duplicate screening."""
from fastapi import FastAPI

app = FastAPI(title="M8 Ideation")


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/propose")
def propose(request: dict):
    niche = request["niche"].strip()
    gaps = request["gaps"]
    ideas = []
    seen = set()
    for gap in gaps[:6]:
        subject = gap["quote"].partition(". ")[0][:85].strip()
        if not subject or subject.casefold() in seen:
            continue
        seen.add(subject.casefold())
        ideas.append({
            "title": f"{niche.title()} assistant: {subject}",
            "summary": f"Build a small tool to address the workflow described in {gap['evidence_id']}.",
            "text": f"{niche} {subject}", "evidence_ids": [gap["evidence_id"]],
            "debate": [
                {"agent": "Ideator", "claim": "A narrowly scoped workflow tool may help."},
                {"agent": "Gap Analyst", "evidence_id": gap["evidence_id"]},
                {"agent": "Skeptic", "claim": "A single question establishes a candidate problem only."},
            ],
        })
    return {"ideas": ideas[:3]}
