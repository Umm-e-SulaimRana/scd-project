"""Workflow transitions and evidence-backed orchestration."""
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from services.agentops.main import TraceEvent, trace
from services.analyst.main import analyse
from services.ideation.main import propose
from services.kb.main import Search, cards, search
from services.orchestrator.cache import cached_scores
from services.scouts.main import ScoutRequest, scout
from services.validators.main import score
from services.verdict.main import assess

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
    trace(TraceEvent(
        run_id=run["id"], agent=agent, action=kind, status="error" if kind == "error" else "ok",
        latency_ms=latency_ms, cost_usd=0,
    ))


async def call(service, path, local, payload=None):
    base = os.getenv(f"{service.upper()}_URL")
    for attempt in range(2):
        try:
            if base:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    response = await client.post(base + path, json=payload)
                    response.raise_for_status()
                    return response.json()
            return await asyncio.wait_for(local(), timeout=8)
        except (TimeoutError, httpx.TransportError):
            if attempt:
                raise
            await asyncio.sleep(0.15)


async def retrieve(text):
    payload = {"query": text[:3000], "limit": 15}
    result = await call("kb", "/search", lambda: asyncio.to_thread(search, Search(**payload)), payload)
    return result["evidence"]


async def validate(run, text, effort, idea_id=None, version=1, evidence=None):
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
        score_key, lambda: call("validators", "/score", lambda: score(payload), payload)
    )
    event(run, "tool_call", "Redis" if cache_hit else "Validators",
          {"cache_hit": cache_hit, "dimensions": len(scores)}, (time.perf_counter() - started) * 1000)
    cited_ids = {evidence_id for item in scores for evidence_id in item["evidence_ids"]}
    cited = [item for item in evidence if item["evidence_id"] in cited_ids]
    request = {
        "idea_id": idea_id or uuid4().hex, "run_id": run["id"], "version": version, "profile": profile,
        "scores": scores, "evidence": cited, "effort_hours_estimate": effort,
        "evidence_summary": {
            "n_sources": len({item["url"] for item in cited}),
            "n_platforms": len({item["source"] for item in cited}),
        },
        "risk_blockers": [], "duplicate_product": None, "accepted_objections": [],
    }
    event(run, "agent_started", "Verdict Engine", {"idea_id": request["idea_id"]})
    result = await call("verdict", "/verdict", lambda: asyncio.to_thread(assess, request), request)
    return {"id": request["idea_id"], "title": text[:100], "text": text, "verdict": result, "request": request}


async def execute(run, persist):
    transition(run, "running")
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
            ideas = [await validate(run, run["text"], run["effort"])]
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
            niche_result = analyse({"cards": catalogue["cards"], "evidence": evidence})
            event(run, "agent_started", "Ideator", {"gaps": len(niche_result["gaps"])})
            suggestions = propose({"niche": run["text"], "gaps": niche_result["gaps"]})["ideas"]
            ideas = []
            for suggestion in suggestions:
                idea = await validate(run, suggestion["text"], run["effort"] or 24)
                ideas.append({**idea, "title": suggestion["title"], "summary": suggestion["summary"],
                              "debate": suggestion["debate"]})
            ideas.sort(key=lambda idea: -(idea["verdict"]["score"] or 0))
        await asyncio.to_thread(persist, run["owner"], ideas)
        run["result"] = {"ideas": [{key: value for key, value in idea.items() if key != "request"} for idea in ideas]}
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
