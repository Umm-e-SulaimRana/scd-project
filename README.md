# Idea Go / No-Go

A CS4032 project that helps students discover project ideas and validate them against cited public evidence. It includes a browser interface, live workflow events, profiles, approval gates, idea history, comparison and a deterministic verdict engine.

## Run locally

From the repository root with Python 3.12 and Bash:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./scripts/local.sh
```

In a second terminal with the same environment activated, import the supplied live corpus:

```sh
python -m jobs.ingestion.snapshot restore data/live-cards.jsonl
curl -fsS http://127.0.0.1:8006/stats
KB_DATABASE="$PWD/runtime/kb.sqlite3" python -m eval.live_retrieval eval/live_queries.jsonl
```

Visit http://127.0.0.1:8000, create an account and save a profile. Try Discover using `Rust gateway for A2A and MCP protocols` or Validate using a specific idea with an effort estimate. The local AgenticOps dashboard is at http://127.0.0.1:8013/dashboard. No hosted credentials are required for the rule baseline.

## Refresh live evidence

```sh
python -m jobs.ingestion.run --pages 4 --hn-items 25 "campus scheduling" "student productivity"
python -m jobs.ingestion.snapshot export cards-refreshed.jsonl
```

M4 collects only via M5 from the Hacker News Firebase API, GitHub REST API and npm registry. M5 verifies allow-listed HTTPS origins, robots rules, pacing and response size. Set `TOOLS_PROXY` and `TOOLS_CA_BUNDLE` only when your deployment environment requires an explicit proxy and CA. GitHub API quotas apply. Pause ingestion while exporting with the paginated exporter.

## Tests and deployment

```sh
python -m unittest discover -s tests -v
python -m eval.run_retrieval
node --check services/gateway/web/app.js
```

The first command runs technical tests including mock upstream edge cases. The second runs a synthetic regression gate. Use the separate live retrieval command above for the measured public-corpus result.

Docker Compose can use Postgres and Redis. Copy `.env.example` to `.env` and set a local database password before running `docker compose up --build`. To use a cluster, build commit-tagged images with `./scripts/build-images.sh "$(git rev-parse HEAD)"`, then run `./scripts/deploy-kind.sh "$(git rev-parse HEAD)"` on a configured kind cluster that enforces NetworkPolicy and has a default storage class. Check egress using `./scripts/network-policy-test.sh`. The current single-replica cluster configuration uses SQLite for local persistence. Container and cluster execution are pending verification.

The model service and training scripts are under `services/scorer` and `jobs/finetune`. The default gateway uses rules. Training and comparison require a reviewed dataset and configured model. See `docs/verification.md` for verified evidence and submission gaps.

### Split workflow services

`scripts/build-images.sh <tag>` builds separate images for orchestration,
niche analysis, ideation, validation, verdict and critique.
`scripts/deploy-kind.sh <tag>` loads them into the selected kind cluster.
The Kubernetes gateway forwards Validate to the orchestrator and relays
its progress messages over the existing SSE connection. Discover keeps its
interactive workflow state in the gateway and calls the module Services.
The local Python and Compose workflows can still use in-process handlers.

### Compare verdicts with reviewed labels

Restore the public snapshot into the knowledge base first. Use a separate JSONL
set, excluded from scorer training, with one object per idea containing `id`,
`idea`, `profile`, `effort_hours`, `reviewer` and `human_verdict`.
Run `python -m eval.verdicts path/to/reviewed.jsonl` against each config using
`VERDICT_CONFIG_PATH`. The output records agreement, a confusion matrix and
false GO decisions on human NO-GO cases. Use `--baseline before.json` to fail
on regression against the same labelled cases.
