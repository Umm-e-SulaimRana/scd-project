"""M13 run trace storage and operator metrics."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="M13 AgenticOps")


class TraceEvent(BaseModel):
    run_id: str = Field(min_length=1, max_length=128)
    agent: str = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=100)
    status: str
    latency_ms: float = Field(ge=0)
    cost_usd: float = Field(ge=0)
    cache_hit: bool = False
    rubric_version: str | None = None
    prompt_version: str | None = None
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def connect():
    path = Path(os.getenv("TRACE_DATABASE", "/tmp/idea-traces.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS traces (id INTEGER PRIMARY KEY, run_id TEXT, event TEXT)"
    )
    connection.execute("CREATE INDEX IF NOT EXISTS traces_by_run ON traces(run_id, id)")
    return connection


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    with closing(connect()) as connection:
        connection.execute("SELECT 1 FROM traces LIMIT 1")
    return {"status": "ok"}


@app.post("/trace", status_code=201)
def trace(event: TraceEvent):
    with closing(connect()) as connection, connection:
        inserted = connection.execute(
            "INSERT INTO traces (run_id, event) VALUES (?, ?)", (event.run_id, event.model_dump_json())
        )
        return {"id": inserted.lastrowid}


@app.get("/runs/{run_id}/trace")
def read_trace(run_id: str, after: int = Query(0, ge=0)):
    with closing(connect()) as connection:
        rows = connection.execute(
            "SELECT id, event FROM traces WHERE run_id = ? AND id > ? ORDER BY id LIMIT 500",
            (run_id, after),
        ).fetchall()
    return {"events": [{"id": index, **json.loads(raw)} for index, raw in rows]}


@app.get("/metrics")
def metrics():
    with closing(connect()) as connection:
        row = connection.execute("""
            SELECT count(DISTINCT run_id), count(*),
            count(*) FILTER (WHERE json_extract(event, '$.status') = 'error'),
            coalesce(sum(json_extract(event, '$.cost_usd')), 0),
            coalesce(avg(json_extract(event, '$.latency_ms')), 0)
            FROM traces
        """).fetchone()
    return dict(zip(("runs", "events", "errors", "cost_usd", "mean_latency_ms"), row))


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Agent operations</title><style>
body{font:1.1rem system-ui;max-width:42rem;margin:4rem auto;padding:0 1rem;color:#1a3044}
dl{display:grid;grid-template-columns:2fr 1fr;gap:1rem;padding:1rem;background:#eff5f7}
</style><h1>Agent operations</h1><p id="status" role="status"></p><dl id="metrics"></dl><script>
const labels = {runs:'Runs', events:'Trace events', errors:'Errors',
cost_usd:'Cost (USD)', mean_latency_ms:'Mean latency (ms)'};
async function refresh() {
  const status = document.getElementById('status');
  try {
    const response = await fetch('/metrics');
    if (!response.ok) throw new Error();
    const data = await response.json();
    const list = document.getElementById('metrics');
    list.replaceChildren();
    for (const [key, value] of Object.entries(data)) {
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = labels[key];
      detail.textContent = Number(value).toLocaleString(undefined, {maximumFractionDigits: 4});
      list.append(term, detail);
    }
    status.textContent = 'Updated ' + new Date().toLocaleTimeString();
  } catch (error) {
    status.textContent = 'Metrics unavailable';
  }
}
refresh();
setInterval(refresh, 5000);
</script></html>"""
