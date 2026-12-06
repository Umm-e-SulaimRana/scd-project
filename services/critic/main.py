"""Review stored citations and independently verify Skeptic evidence."""
from fastapi import FastAPI

from services.kb.main import relevant_terms

app = FastAPI(title="M12 Critic")


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/check")
def check(request: dict):
    idea_terms = set(relevant_terms(request["idea"]))
    supported = [
        item["evidence_id"] for item in request["evidence"]
        if len(idea_terms.intersection(relevant_terms(item["quote"]))) >= 2
    ]
    unsupported = [item["evidence_id"] for item in request["evidence"] if item["evidence_id"] not in supported]
    return {"supported_ids": supported, "unsupported_ids": unsupported}
