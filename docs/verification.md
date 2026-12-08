# Evidence inventory

| Requirement | Evidence |
| --- | --- |
| UI profile, approval, verdict, history, what-if | Browser screenshots in `docs/evidence/screenshots` |
| Live data ingestion | `data/live-cards.jsonl` and `docs/evidence/live-ingestion-log.jsonl` |
| Retrieval results | `docs/evidence/live-retrieval.json`, with 20 URL-labelled known-item queries in `eval/live_queries.jsonl` |
| Per-run trace and dashboard | Browser screenshots, obtained from local Uvicorn services |
| Ingestion drift | `docs/evidence/ingestion-drift.json`, based on two observed corpus sizes |
| Scorer comparison | Pending review-labelled data, configured hosted scorer and model training |
| Docker, Jenkins and Kubernetes execution | Configuration and scripts included. Cluster and Jenkins execution pending. |
| GitHub protection, PRs and Actions runs | Publishing pending repository write access. |
| Partner signatures and review | Pending course approval of solo exception. |

## December 8 completion audit

| Requirement | Observed result or remaining dependency |
| --- | --- |
| Snapshot and retrieval | 1,621 public cards from GitHub (800), npm (796) and Hacker News (25). Twenty known-item queries returned recall@5 of 1.0 and MRR@5 of 0.975. PR checks now rerun this snapshot evaluation. |
| Workflow services | Eight Uvicorn processes exercised the gateway and separate modules over HTTP. Validate abstained on the thin-evidence query and emitted seven progress events. Discover returned one idea and emitted nine progress events. |
| Verdict challenge | The 20-test suite passes. A supported pasted excerpt preserved the score at 2.0. A verified Skeptic objection reduces the matching score and confidence. |
| Kubernetes and Jenkins | Deployment inputs, snapshot seed Job, smoke command and nightly retrieval stage are included. Cluster rollout, rollback, NetworkPolicy enforcement, measured resource sizing and green and red Jenkins runs still need execution evidence. |
| Scoring and tuning | The trainer requires 300 examples and 60 human-reviewed labels. Reviewed ideas are held out of training. A separate verdict evaluator accepts reviewer-labelled cases and produces a confusion matrix. Human review, model training, deployment and comparison remain open. |
| Report and submission | The existing report predates these changes. Regenerate the final report when deployment and model results are available. The solo exception and contribution signature remain outstanding. |
