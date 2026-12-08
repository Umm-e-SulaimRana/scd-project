"""Student-facing API and local web application."""
import asyncio
import os
import re
import sqlite3
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from psycopg.errors import UniqueViolation
except ImportError:
    UniqueViolation = sqlite3.IntegrityError

from services.critic.main import check
from services.gateway import store
from services.orchestrator.main import dispatch_validation, execute, stream
from services.verdict.main import DIMENSIONS, assess

app = FastAPI(title="Idea Go/No-Go")
runs: dict[str, dict] = {}
tasks: set[asyncio.Task] = set()
assets = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=assets, check_dir=False), name="assets")


class Account(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class Profile(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=30)
    interests: list[str] = Field(default_factory=list, max_length=30)
    hours_per_week: int = Field(default=8, ge=1, le=100)
    weeks_available: int = Field(default=8, ge=1, le=52)
    team_size: int = Field(default=1, ge=1, le=10)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Literal["startup", "portfolio", "course_project"] = "course_project"


class Start(BaseModel):
    text: str = Field(min_length=3, max_length=3000)
    effort: int | None = Field(default=None, ge=1, le=10000)
    deep_search: bool = False


class Answer(BaseModel):
    effort: int = Field(ge=1, le=10000)


class Approval(BaseModel):
    approved: bool


class Challenge(BaseModel):
    dimension: Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    evidence_id: str = Field(max_length=100)
    excerpt: str = Field(default="", max_length=500)


def user(session: str | None = Cookie(default=None)):
    owner = store.authenticate(session) if session else None
    if not owner:
        raise HTTPException(401, "Sign in first")
    return owner


def public(idea):
    return {key: value for key, value in idea.items() if key != "request"}


def get_run(run_id, owner):
    run = runs.get(run_id)
    if not run or run["owner"] != owner:
        raise HTTPException(404, "Run not found")
    return run


@app.get("/")
def index():
    return FileResponse(assets / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    with store.database() as db:
        db.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/auth/register", status_code=201)
def register(account: Account):
    email = account.email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email address")
    try:
        store.register(email, account.password, Profile().model_dump())
    except (sqlite3.IntegrityError, UniqueViolation) as exc:
        raise HTTPException(409, "Account already exists") from exc
    return {"status": "registered"}


@app.post("/auth/login")
def login(account: Account, response: Response):
    token = store.login(account.email.strip().casefold(), account.password)
    if not token:
        raise HTTPException(401, "Invalid credentials")
    response.set_cookie("session", token, httponly=True, samesite="strict",
                        secure=os.getenv("SECURE_COOKIE") == "true", max_age=86400)
    return {"status": "signed in"}


@app.get("/profile")
def get_profile(owner: str = Depends(user)):
    return store.profile(owner)


@app.put("/profile")
def save_profile(profile: Profile, owner: str = Depends(user)):
    return store.profile(owner, profile.model_dump())


@app.post("/runs/{kind}")
async def start(kind: Literal["discover", "validate"], body: Start, owner: str = Depends(user)):
    recent = [run for run in runs.values() if run["owner"] == owner and run["state"] not in {"completed", "failed"}]
    if len(recent) >= 3:
        raise HTTPException(429, "Wait for an active run to finish")
    run_id = uuid4().hex
    run = {
        "id": run_id, "kind": kind, "owner": owner, "state": "queued", "profile": store.profile(owner),
        "events": [], "result": None, "approval": None, "approval_event": asyncio.Event(),
        "answer_event": asyncio.Event(), **body.model_dump(),
    }
    runs[run_id] = run
    task = asyncio.create_task(execute(run, store.save_ideas))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"run_id": run_id}


@app.get("/runs/{run_id}")
def status(run_id: str, owner: str = Depends(user)):
    run = get_run(run_id, owner)
    return {"run_id": run_id, "status": run["state"], "result": run["result"]}


@app.get("/runs/{run_id}/events")
def events(run_id: str, owner: str = Depends(user)):
    return StreamingResponse(stream(get_run(run_id, owner)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/runs/{run_id}/answer")
async def answer(run_id: str, body: Answer, owner: str = Depends(user)):
    run = get_run(run_id, owner)
    if run["state"] != "awaiting_answer" or run["answer_event"].is_set():
        raise HTTPException(409, "No pending question")
    run["effort"] = body.effort
    run["answer_event"].set()
    return {"status": "accepted"}


@app.post("/runs/{run_id}/approve")
async def approve(run_id: str, body: Approval, owner: str = Depends(user)):
    run = get_run(run_id, owner)
    if run["state"] != "awaiting_approval" or run["approval_event"].is_set():
        raise HTTPException(409, "No pending approval")
    run["approval"] = body.approved
    run["approval_event"].set()
    return {"status": "accepted"}


@app.get("/ideas")
def history(owner: str = Depends(user)):
    return [public(idea) for idea in store.ideas(owner)]


@app.get("/ideas/{idea_id}/versions")
def versions(idea_id: str, owner: str = Depends(user)):
    return [public(idea) for idea in store.ideas(owner, idea_id)]


@app.post("/ideas/{idea_id}/challenge")
def challenge(idea_id: str, body: Challenge, owner: str = Depends(user)):
    rows = store.ideas(owner, idea_id)
    if not rows:
        raise HTTPException(404, "Idea not found")
    idea = rows[0]
    request = idea["request"]
    dimension_score = next(row for row in request["scores"] if row["dimension"] == body.dimension)
    if body.evidence_id not in dimension_score["evidence_ids"]:
        raise HTTPException(422, "This citation is not linked to that dimension")
    dimension_ids = dimension_score["evidence_ids"]
    citations = [item for item in request["evidence"] if item["evidence_id"] in dimension_ids]
    review = check({"idea": idea["text"], "evidence": citations})
    supported_ids = set(review["supported_ids"])
    removed_ids = [citation for citation in dimension_ids if citation not in supported_ids]
    if not removed_ids:
        return {"status": "defended", "supported": True, "reason": "defended", "idea": public(idea)}

    dimension_score["evidence_ids"] = [citation for citation in dimension_ids if citation in supported_ids]
    if not dimension_score["evidence_ids"]:
        dimension_score.update(score=None, confidence=0, reason="The critic found no relevant citations.")
    cited_ids = {citation for score in request["scores"] for citation in score["evidence_ids"]}
    request["evidence"] = [item for item in request["evidence"] if item["evidence_id"] in cited_ids]
    request["evidence_summary"] = {
        "n_sources": len({item["url"] for item in request["evidence"]}),
        "n_platforms": len({item["source"] for item in request["evidence"]}),
    }
    request["version"] += 1
    idea["verdict"] = assess(request)
    store.save_ideas(owner, [idea])
    return {"status": "revised", "supported": bool(supported_ids), "removed_ids": removed_ids,
            "reason": "Unsupported citations removed. Verdict recalculated.", "idea": public(idea)}


@app.post("/ideas/{idea_id}/whatif")
async def whatif(idea_id: str, body: Start, owner: str = Depends(user)):
    rows = store.ideas(owner, idea_id)
    if not rows:
        raise HTTPException(404, "Idea not found")
    latest = rows[0]
    run = {"id": uuid4().hex, "profile": store.profile(owner), "events": []}
    effort = body.effort or latest["request"]["effort_hours_estimate"]
    idea = await dispatch_validation(run, body.text, effort, idea_id, latest["verdict"]["version"] + 1)
    store.save_ideas(owner, [idea])
    return public(idea)


@app.get("/compare")
def compare(left: str, right: str, owner: str = Depends(user)):
    selections = [store.ideas(owner, identifier) for identifier in (left, right)]
    if any(not rows for rows in selections):
        raise HTTPException(404, "Idea not found")
    return {"dimensions": DIMENSIONS, "ideas": [public(rows[0]) for rows in selections]}
