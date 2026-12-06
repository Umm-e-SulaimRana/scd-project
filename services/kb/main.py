"""Persistent evidence cards and hybrid retrieval."""
import hashlib
import math
import os
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field, HttpUrl

app = FastAPI(title="M6 Knowledge Base")


class Card(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=4000)
    text: str = Field(min_length=1, max_length=20000)
    source: str = Field(min_length=1, max_length=64)
    url: HttpUrl
    published_at: date
    fetched_at: date = Field(default_factory=lambda: datetime.now(timezone.utc).date())
    niche_tags: list[str] = Field(default_factory=list, max_length=32)
    problem: str = ""
    customer: str = ""
    stage: str = "unknown"
    funding_usd: int | None = None


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=3000)
    source: str | None = None
    niche: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    limit: int = Field(default=5, ge=1, le=50)


class Batch(BaseModel):
    cards: list[Card] = Field(max_length=200)


@contextmanager
def database():
    path = Path(os.getenv("KB_DATABASE", "/tmp/idea-kb.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    try:
        with connection:
            connection.execute("CREATE TABLE IF NOT EXISTS cards (id TEXT PRIMARY KEY, url TEXT UNIQUE, data TEXT)")
            connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(id UNINDEXED, quote)")
            yield connection
    finally:
        connection.close()


def tokens(value: str):
    return re.findall(r"[^\W_]+", value.casefold())


def embedding(value: str):
    vector = [0.0] * 128
    for term, count in Counter(tokens(value)).items():
        digest = hashlib.blake2b(term.encode(), digest_size=4).digest()
        index = int.from_bytes(digest[:2], "big") % len(vector)
        vector[index] += (1 if digest[2] & 1 else -1) * (1 + math.log(count))
    norm = math.sqrt(sum(x * x for x in vector)) or 1
    return [round(x / norm, 6) for x in vector]


def canonical(url: str):
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip("/") or "/", parsed.query, ""))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    with database() as connection:
        connection.execute("SELECT 1 FROM cards LIMIT 1")
    return {"status": "ok"}


@app.post("/ingest")
def ingest(batch: Batch):
    inserted = 0
    with database() as connection:
        for card in batch.cards:
            url = canonical(str(card.url))
            card_id = "card_" + hashlib.sha256(url.encode()).hexdigest()[:16]
            cursor = connection.execute(
                "INSERT OR IGNORE INTO cards VALUES (?, ?, ?)", (card_id, url, card.model_dump_json())
            )
            if not cursor.rowcount:
                continue
            inserted += 1
            words = f"{card.name}. {card.text}".split()
            for index, offset in enumerate(range(0, len(words), 100)):
                quote = " ".join(words[offset:offset + 120])
                connection.execute("INSERT INTO chunks VALUES (?, ?)", (f"{card_id}#c{index}", quote))
    return {"inserted": inserted, "duplicates": len(batch.cards) - inserted}


@app.get("/cards")
def cards(offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=250)):
    with database() as connection:
        rows = connection.execute(
            "SELECT id, data FROM cards ORDER BY id LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
        total = connection.execute("SELECT count(*) FROM cards").fetchone()[0]
    items = []
    for card_id, raw in rows:
        card = Card.model_validate_json(raw)
        items.append({"id": card_id, **card.model_dump(mode="json"), "embedding": embedding(card.text)})
    return {"cards": items, "total": total}


@app.get("/stats")
def stats():
    with database() as connection:
        rows = connection.execute("SELECT data FROM cards").fetchall()
    records = [Card.model_validate_json(raw) for (raw,) in rows]
    return {
        "total": len(records),
        "sources": dict(Counter(record.source for record in records)),
        "niches": dict(Counter(tag for record in records for tag in record.niche_tags)),
        "last_fetched_at": max((record.fetched_at for record in records), default=None),
    }


def relevant_terms(text):
    stop_words = {"a", "an", "and", "for", "in", "of", "on", "or", "the", "to", "with"}
    return list(dict.fromkeys(term for term in tokens(text) if term not in stop_words))


@app.post("/search")
def search(request: Search):
    terms = relevant_terms(request.query)[:40]
    if not terms:
        return {"evidence": []}
    expression = " OR ".join(f'"{term}"' for term in terms)
    with database() as connection:
        lexical = connection.execute(
            "SELECT id FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks), id", (expression,)
        ).fetchall()
        rows = connection.execute("SELECT id, data FROM cards").fetchall()
        chunks = connection.execute("SELECT id, quote FROM chunks").fetchall()
    matching = {}
    for card_id, raw in rows:
        card = Card.model_validate_json(raw)
        if request.source and card.source.casefold() != request.source.casefold():
            continue
        if request.niche and request.niche.casefold() not in {tag.casefold() for tag in card.niche_tags}:
            continue
        if request.date_from and card.published_at < request.date_from:
            continue
        if request.date_to and card.published_at > request.date_to:
            continue
        matching[card_id] = card
    query_vector = embedding(request.query)
    bm25_rank = {row[0]: index for index, row in enumerate(lexical, 1)}
    ranked = []
    now = datetime.now(timezone.utc).isoformat()
    term_set = set(terms)
    minimum_overlap = (len(terms) + 1) // 2 if len(terms) < 4 else 2
    for evidence_id, quote in chunks:
        card_id = evidence_id.split("#", 1)[0]
        card = matching.get(card_id)
        if card is None:
            continue
        quote_terms = set(tokens(quote))
        overlap = len(term_set & quote_terms)
        if overlap < minimum_overlap:
            continue
        similarity = sum(a * b for a, b in zip(query_vector, embedding(quote)))
        rank = bm25_rank.get(evidence_id, 1000)
        relevance = 0.4 * similarity + 0.35 * overlap / len(terms) + 0.25 * 20 / (20 + rank)
        ranked.append((relevance, {
            "evidence_id": evidence_id, "card_id": card_id, "quote": quote,
            "source": card.source, "url": str(card.url), "retrieved_at": now,
            "card_name": card.name, "card_summary": card.summary,
        }))
    ranked.sort(key=lambda entry: (-entry[0], entry[1]["evidence_id"]))
    return {"evidence": [item for _, item in ranked[:request.limit]]}
