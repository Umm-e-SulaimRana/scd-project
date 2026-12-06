"""Conservative citation checking for challenges."""
import re

from fastapi import FastAPI

app = FastAPI(title="M12 Critic")


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/check")
def check(request: dict):
    evidence = {item["evidence_id"]: item["quote"] for item in request["evidence"]}
    quote = evidence.get(request.get("evidence_id"))
    excerpt = " ".join(request.get("excerpt", "").casefold().split())
    supported = bool(quote and len(re.findall(r"\w+", excerpt)) >= 4
                     and excerpt in " ".join(quote.casefold().split()))
    return {"supported": supported, "reason": "Verified quoted excerpt." if supported
            else "Provide an exact excerpt of at least four words from a cited item."}
