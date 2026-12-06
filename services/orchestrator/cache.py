"""Optional Redis cache for score requests with versioned rubric fingerprints."""
import hashlib
import json
import os
from pathlib import Path


def key_for(payload):
    directory = Path(__file__).resolve().parents[2] / "rubrics"
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode())
    digest.update(os.getenv("SCORER_URL", "").encode())
    digest.update(os.getenv("SCORER_REVISION", "rule-baseline-v1").encode())
    for path in sorted(directory.glob("*.md")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return "scd:scores:" + digest.hexdigest()


async def cached_scores(payload, compute):
    if not (url := os.getenv("REDIS_URL")):
        return await compute(), False

    from redis.asyncio import Redis
    from redis.exceptions import RedisError

    key = key_for(payload)
    async with Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1) as client:
        try:
            raw = await client.get(key)
        except RedisError:
            return await compute(), False
        if raw:
            return json.loads(raw), True
        scores = await compute()
        try:
            await client.setex(key, 1800, json.dumps(scores))
        except RedisError:
            pass
        return scores, False
