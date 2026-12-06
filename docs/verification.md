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
