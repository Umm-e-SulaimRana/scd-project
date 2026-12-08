"""Workflow transitions and evidence-backed orchestration."""
import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from services.agentops.main import TraceEvent, trace
from services.analyst.main import analyse
from services.critic.main import check
from services.ideation.main import propose
from services.kb.main import Search, cards, relevant_terms, search, tokens
from services.orchestrator.cache import cached_scores
from services.scouts.main import ScoutRequest, scout
from services.validators.main import score
from services.verdict.main import assess

app = FastAPI(title="M3 Orchestrator")

RUN_BUDGET = float(os.getenv("RUN_BUDGET_USD", "0.01"))
DEEP_SEARCH_ESTIMATE = 0.02

TRANSITIONS = {
    "queued": {"running"},
    "running": {"awaiting_approval", "awaiting_answer", "completed", "failed"},
    "awaiting_approval": {"running", "failed"},
    "awaiting_answer": {"running", "failed"},
}


def transition(run, state):
    if state not in TRANSITIONS.get(run["state"], set()):
        raise ValueError(f"Invalid state transition: {run['state']} to {state}")
    run["state"] = state


def event(run, kind, agent, detail, latency_ms=0):
    entry = {
        "type": kind, "agent": agent, "detail": detail, "cost_usd_total": 0.0,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    run["events"].append(entry)
    record = TraceEvent(
        run_id=run["id"], agent=agent, action=kind, status="error" if kind == "error" else "ok",
        latency_ms=latency_ms, cost_usd=0, cache_hit=detail.get("cache_hit", False),
    )
    if base := os.getenv("AGENTOPS_URL"):
        try:
            httpx.post(base + "/trace", json=record.model_dump(mode="json"), timeout=1,
                       trust_env=False).raise_for_status()
            return
        except httpx.HTTPError:
            pass
    trace(record)


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


async def call(service, path, local, payload=None, timeout=8):
    base = os.getenv(f"{service.upper()}_URL")
    for attempt in range(2):
        try:
            if base:
                async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                    response = await client.post(base + path, json=payload)
                    response.raise_for_status()
                    return response.json()
            return await asyncio.wait_for(local(), timeout=timeout)
        except (TimeoutError, httpx.TransportError):
            if attempt:
                raise
            await asyncio.sleep(0.15)


async def retrieve(text):
    payload = {"query": text[:3000], "limit": 15}
    result = await call("kb", "/search", lambda: asyncio.to_thread(search, Search(**payload)), payload)
    return result["evidence"]


RISK_PATTERNS = {
    "Storing user passwords": r"stor(?:e|es|ing) (?:user |users' )?passwords?",
    "Biometric data": r"biometrics?",
    "Surveillance": r"surveillance",
    "Payment processing": r"payment processing",
    "Medical diagnosis": r"medical diagnos(?:is|es)",
    "Scraping logins": r"scrap(?:e|es|ing) logins?",
}


def find_risk_blockers(text):
    normalized = " ".join(tokens(text))
    return [label for label, pattern in RISK_PATTERNS.items()
            if re.search(rf"\b(?:{pattern})\b", normalized)]


def find_duplicate(text, evidence):
    idea_terms = set(tokens(text))
    if not idea_terms:
        return None
    best_similarity = 0
    duplicate = None
    for item in evidence:
        name = item.get("card_name")
        if not name or item["source"].casefold() not in {"github", "npm", "hackernews"}:
            continue
        for description in (name, item.get("card_summary", "")):
            card_terms = set(tokens(description))
            overlap = len(idea_terms & card_terms)
            if idea_terms != card_terms and (
                overlap < 3 or overlap / len(idea_terms) < 0.8 or overlap / max(1, len(card_terms)) < 0.5
            ):
                continue
            similarity = overlap / len(idea_terms | card_terms)
            if similarity > best_similarity:
                best_similarity = similarity
                duplicate = f"{name} ({item['url']})"
    return duplicate


async def validate(run, text, effort, idea_id=None, version=1, evidence=None, accepted_objections=()):
    started = time.perf_counter()
    evidence = await retrieve(text) if evidence is None else evidence
    event(run, "tool_call", "Knowledge Base", {"citations": len(evidence)},
          (time.perf_counter() - started) * 1000)
    event(run, "agent_started", "Validators", {"scorers": 4})
    profile = run["profile"]
    payload = {"evidence": evidence, "text": text, "profile": profile, "effort": effort}
    score_key = {**payload, "evidence": [
        {key: value for key, value in item.items() if key != "retrieved_at"} for item in evidence
    ]}
    started = time.perf_counter()
    scores, cache_hit = await cached_scores(
        score_key, lambda: call("validators", "/score", lambda: score(payload), payload, timeout=30)
    )
    event(run, "tool_call", "Redis" if cache_hit else "Validators",
          {"cache_hit": cache_hit, "dimensions": len(scores)}, (time.perf_counter() - started) * 1000)
    cited_ids = {evidence_id for item in scores for evidence_id in item["evidence_ids"]}
    cited_ids.update(item["evidence_id"] for item in accepted_objections)
    cited = [item for item in evidence if item["evidence_id"] in cited_ids]
    duplicate = find_duplicate(text, evidence)
    request = {
        "idea_id": idea_id or uuid4().hex, "run_id": run["id"], "version": version, "profile": profile,
        "scores": scores, "evidence": cited, "effort_hours_estimate": effort,
        "evidence_summary": {
            "n_sources": len({item["url"] for item in cited}),
            "n_platforms": len({item["source"] for item in cited}),
        },
        "risk_blockers": find_risk_blockers(text), "duplicate_product": duplicate,
        "direct_duplicate": duplicate is not None,
        "accepted_objections": list(accepted_objections),
    }
    event(run, "agent_started", "Verdict Engine", {"idea_id": request["idea_id"]})
    result = await call("verdict", "/verdict", lambda: asyncio.to_thread(assess, request), request)
    return {"id": request["idea_id"], "title": text[:100], "text": text, "verdict": result, "request": request}


async def dispatch_validation(run, text, effort, idea_id=None, version=1):
    if not (base := os.getenv("ORCHESTRATOR_URL")):
        return await validate(run, text, effort, idea_id, version)
    event(run, "agent_started", "Orchestrator", {"workflow": "validate"})
    payload = {"run_id": run["id"], "profile": run["profile"], "text": text,
               "effort": effort, "idea_id": idea_id, "version": version}
    async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
        async with client.stream("POST", base + "/validate", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                message = json.loads(line)
                if "idea" in message:
                    return message["idea"]
                run["events"].append(message["event"])
    raise RuntimeError("Orchestrator ended without returning a verdict")


async def debate_round(run, suggestion, number):
    text = suggestion["text"]
    # Lead with the gap terms so a long niche description cannot displace them.
    query = " ".join(relevant_terms(f"{suggestion['title']} {text}"))
    evidence = await retrieve(query)
    debate = [
        {"round": number, "agent": "Ideator", "claim": suggestion["summary"],
         "evidence_ids": suggestion["evidence_ids"]},
        {"round": number, "agent": "Skeptic", "action": "searched", "query": query,
         "evidence_ids": [item["evidence_id"] for item in evidence]},
    ]
    match = next(
        (item for item in evidence if find_duplicate(text, [item])
         or find_duplicate(suggestion["title"], [item])), None
    )
    if match:
        debate.append({"round": number, "agent": "Skeptic", "action": "objection",
                       "evidence_id": match["evidence_id"], "claim": "An existing card duplicates this idea."})
    competitors = [
        item for item in evidence if item["source"].casefold() in {"github", "npm"}
        and item["evidence_id"] not in suggestion["evidence_ids"]
    ]
    covers_gap = next((item for item in competitors if find_duplicate(suggestion["focus"], [item])), None)
    candidate = match or covers_gap or (competitors[0] if competitors else None)
    if not candidate:
        return debate, evidence, [], False
    objection = {"round": number, "agent": "Skeptic", "dimension": "competition",
                 "evidence_id": candidate["evidence_id"]}
    if not match:
        debate.append({**objection, "action": "objection",
                       "claim": (f"Existing product covers the proposed gap: {candidate['card_name']}."
                                 if covers_gap else f"Potential competitor: {candidate.get('card_name') or candidate['url']}.")})
    review_request = {"idea": text, "evidence": evidence}
    review = await call("critic", "/check", lambda: asyncio.to_thread(check, review_request), review_request)
    verified = candidate["evidence_id"] in review["supported_ids"]
    debate.append({"round": number, "agent": "Critic", "action": "verified" if verified else "rejected",
                   "evidence_id": candidate["evidence_id"]})
    dropped = bool(match or (covers_gap and verified))
    if dropped:
        debate.append({"round": number, "agent": "Orchestrator",
                       "action": "dropped_duplicate" if match else "defeated",
                       "evidence_id": candidate["evidence_id"], "verified": verified})
    event(run, "debate_review", "Critic", {"round": number, "verified": verified, "dropped": dropped})
    return debate, evidence, [{**objection, "verified": True}] if verified else [], dropped


async def execute(run, persist):
    transition(run, "running")
    debate = []
    try:
        event(run, "agent_started", "Orchestrator", {"workflow": run["kind"]})
        if run["deep_search"]:
            if DEEP_SEARCH_ESTIMATE > RUN_BUDGET:
                transition(run, "awaiting_approval")
                event(run, "approval_needed", "Orchestrator",
                      {"estimated_cost": DEEP_SEARCH_ESTIMATE, "budget": RUN_BUDGET})
                await asyncio.wait_for(run["approval_event"].wait(), 300)
                transition(run, "running")
            if run["approval"] is not False:
                event(run, "tool_call", "Scouts", {"query": run["text"][:120]})
                try:
                    scout_request = ScoutRequest(query=run["text"][:120], hn_items=3)
                    await call("scouts", "/scout", lambda: scout(scout_request), scout_request.model_dump())
                except (TimeoutError, httpx.HTTPError):
                    event(run, "tool_call", "Scouts", {"status": "unavailable"})
        if run["kind"] == "validate":
            if run["effort"] is None:
                transition(run, "awaiting_answer")
                event(run, "question", "Orchestrator", {"question": "How many hours will the first version take?"})
                await asyncio.wait_for(run["answer_event"].wait(), 300)
                transition(run, "running")
            ideas = [await dispatch_validation(run, run["text"], run["effort"])]
        else:
            evidence = await retrieve(run["text"])
            event(run, "agent_started", "Niche Analyst", {"query": run["text"]})
            if base := os.getenv("KB_URL"):
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    response = await client.get(f"{base}/cards", params={"limit": 100})
                    response.raise_for_status()
                    catalogue = response.json()
            else:
                catalogue = await asyncio.to_thread(cards, 0, 100)
            niche_request = {"cards": catalogue["cards"], "evidence": evidence}
            niche_result = await call("analyst", "/analyse", lambda: asyncio.to_thread(analyse, niche_request),
                                      niche_request)
            event(run, "agent_started", "Ideator", {"gaps": len(niche_result["gaps"])})
            proposal_request = {"niche": run["text"], "gaps": niche_result["gaps"]}
            suggestions = (await call("ideation", "/propose", lambda: asyncio.to_thread(propose, proposal_request),
                                      proposal_request))["ideas"]
            ideas = []
            for number, suggestion in enumerate(suggestions[:3], 1):
                round_debate, evidence, accepted, dropped = await debate_round(run, suggestion, number)
                debate.extend(round_debate)
                if dropped:
                    continue
                idea = await validate(run, suggestion["text"], run["effort"] or 24,
                                      evidence=evidence, accepted_objections=accepted)
                ideas.append({**idea, "title": suggestion["title"], "summary": suggestion["summary"],
                              "debate": round_debate})
            ideas.sort(key=lambda idea: -(idea["verdict"]["score"] or 0))
        await asyncio.to_thread(persist, run["owner"], ideas)
        run["result"] = {"ideas": [{key: value for key, value in idea.items() if key != "request"} for idea in ideas]}
        if run["kind"] == "discover":
            run["result"]["debate"] = debate
        transition(run, "completed")
        event(run, "done", "Orchestrator", {"ideas": len(ideas)})
    except (Exception, asyncio.CancelledError) as exc:
        transition(run, "failed")
        event(run, "error", "Orchestrator", {"message": type(exc).__name__})


async def stream(run):
    cursor = 0
    while True:
        for item in run["events"][cursor:]:
            yield f"data: {json.dumps(item)}\n\n"
            cursor += 1
        if run["state"] in {"completed", "failed"}:
            return
        await asyncio.sleep(0.15)



@app.post("/validate")
async def validate_request(request: dict):
    run = {"id": request["run_id"], "profile": request["profile"], "events": []}
    async def results():
        task = asyncio.create_task(validate(run, request["text"], request["effort"],
                                            idea_id=request.get("idea_id"), version=request.get("version", 1)))
        cursor = 0
        try:
            while True:
                for item in run["events"][cursor:]:
                    yield json.dumps({"event": item}) + "\n"
                    cursor += 1
                if task.done():
                    yield json.dumps({"idea": task.result()}) + "\n"
                    return
                await asyncio.wait({task}, timeout=0.15)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(results(), media_type="application/x-ndjson")
