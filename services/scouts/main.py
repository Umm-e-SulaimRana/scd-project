"""Collect public records only through the tool layer."""
import asyncio
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
import os
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="M4 Scouts")
TOOL_URL = os.getenv("TOOLS_URL", "http://localhost:8005")
KB_URL = os.getenv("KB_URL", "http://localhost:8006")


class ScoutRequest(BaseModel):
    query: str = Field(default="developer tools", min_length=1, max_length=120)
    pages: int = Field(default=1, ge=1, le=10)
    hn_items: int = Field(default=20, ge=0, le=100)


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(value):
    parser = TextParser()
    parser.feed(str(value or ""))
    return " ".join(unescape(" ".join(parser.parts)).split())


def timestamp(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat()
    return datetime.fromisoformat(value).date().isoformat()


def card(source, name, text, url, published, tags=()):
    title = clean(name)[:300]
    content = clean(text)[:20000] or title
    if not title or not url or not published:
        return None
    return {
        "source": source, "name": title, "text": content, "summary": content[:4000],
        "url": url, "published_at": timestamp(published), "niche_tags": list(tags)[:32],
    }


async def fetch(client, url):
    for attempt in range(3):
        result = await client.post(f"{TOOL_URL}/fetch", json={"url": url})
        if result.status_code != 429 or attempt == 2:
            result.raise_for_status()
            return result.json()["body"]
        delay = result.headers.get("retry-after", "")
        await asyncio.sleep(min(int(delay), 10) if delay.isdigit() else 2)
    raise RuntimeError("Unreachable retry state")


async def hackernews(client, request, output):
    if not request.hn_items:
        return
    endpoint = "https://hacker-news.firebaseio.com/v0"
    ids = await fetch(client, f"{endpoint}/showstories.json")
    for item_id in ids[:request.hn_items]:
        item = await fetch(client, f"{endpoint}/item/{int(item_id)}.json")
        if not item or item.get("deleted") or item.get("dead"):
            continue
        output.append(card(
            "hackernews", item.get("title"), item.get("text"),
            f"https://news.ycombinator.com/item?id={item_id}", item.get("time"),
        ))


async def github(client, request, output):
    for page in range(1, request.pages + 1):
        query = urlencode({"q": request.query, "page": page, "per_page": 100, "sort": "stars"})
        data = await fetch(client, f"https://api.github.com/search/repositories?{query}")
        for item in data.get("items", []):
            output.append(card(
                "github", item.get("full_name"), item.get("description"), item.get("html_url"),
                item.get("created_at"), item.get("topics", []),
            ))
        if len(data.get("items", [])) < 100:
            break


async def npm(client, request, output):
    for page in range(request.pages):
        query = urlencode({"text": request.query, "size": 100, "from": 100 * page})
        data = await fetch(client, f"https://registry.npmjs.org/-/v1/search?{query}")
        entries = data.get("objects", [])
        for entry in entries:
            item = entry["package"]
            output.append(card(
                "npm", item.get("name"), item.get("description"), item.get("links", {}).get("npm"),
                item.get("date"), item.get("keywords") or [],
            ))
        if len(entries) < 100:
            break


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/scout")
async def scout(request: ScoutRequest):
    connectors = {"hackernews": hackernews, "github": github, "npm": npm}
    records = {source: [] for source in connectors}
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        outcomes = await asyncio.gather(
            *(connector(client, request, records[source]) for source, connector in connectors.items()),
            return_exceptions=True,
        )
        errors = {
            source: (f"{outcome.response.status_code}: {outcome.response.text[:160]}"
                     if isinstance(outcome, httpx.HTTPStatusError) else type(outcome).__name__)
            for source, outcome in zip(connectors, outcomes)
            if isinstance(outcome, Exception)
        }
        cards = [item for entries in records.values() for item in entries if item is not None]
        inserted = 0
        for offset in range(0, len(cards), 100):
            result = await client.post(f"{KB_URL}/ingest", json={"cards": cards[offset:offset + 100]})
            result.raise_for_status()
            inserted += result.json()["inserted"]
    return {
        "fetched": {source: sum(item is not None for item in entries) for source, entries in records.items()},
        "inserted": inserted, "errors": errors,
    }
