# Scoring model pipeline

Use independently reviewed examples with `idea_id`, `idea`, `dimension`, `evidence`, `target` and `human_reviewed` fields. The target contains `score`, `confidence`, `evidence_ids` and `reason`. Keep the 30-idea verdict labels separate from the training data. Document who reviewed each example outside the model input.

```sh
python -m jobs.finetune.prepare labels.jsonl data/splits
pip install -r jobs/finetune/requirements.txt
python -m jobs.finetune.train data/splits/train.jsonl models/sulaim-scorer
SCORER_ADAPTER=models/sulaim-scorer uvicorn services.scorer.main:app --port 8010
python -m jobs.finetune.compare data/splits/test.jsonl --base "$BASE_SCORE_URL" --tuned "$TUNED_SCORE_URL" --hosted "$HOSTED_SCORE_URL"
```

The comparison expects the /score request and output shape from the scorer service. Record per-call costs where available. Keep absent cost fields as unavailable. The code and serving contract are included. No training or model benchmark has been completed for the submitted snapshot.
