"""Controlled outbound access for public data connectors."""
import asyncio
import ssl
import os
import re
import time
from collections import OrderedDict
from urllib.parse import urlsplit
from protego import Protego

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="M5 Tool Layer")
DEFAULT_HOSTS = "hacker-news.firebaseio.com,api.github.com,registry.npmjs.org"
USER_AGENT = os.getenv("TOOLS_USER_AGENT", "IdeaGoNoGoResearch/1.0")
ROBOTS_AGENT = USER_AGENT.split("/", 1)[0]
INTERVAL = float(os.getenv("TOOLS_DOMAIN_INTERVAL", "1"))
MAX_BYTES = 2_000_000
CACHE_SECONDS = 300
CACHE_SIZE = 256
INSTRUCTION = re.compile(
    r"[^.!?\n]*(?:ignore (?:all |any )?(?:previous|prior|above) instructions|"
    r"reveal (?:the |your )?system prompt|you are now (?:a|an)\b)[^.!?\n]*",
    re.IGNORECASE,
)
locks: dict[str, asyncio.Lock] = {}
next_request: dict[str, float] = {}
cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
robots: dict[str, tuple[float, Protego]] = {}


class FetchRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2048)


def validate_url(url: str) -> str:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(400, "Invalid URL") from exc
    allowed = {host.strip().lower() for host in os.getenv("TOOLS_HOSTS", DEFAULT_HOSTS).split(",")}
    if (
        parsed.scheme != "https" or parsed.hostname not in allowed
        or port not in (None, 443) or parsed.username is not None or parsed.password is not None
        or parsed.fragment or any(char in url for char in ("\\", "\r", "\n", "\t", " "))
    ):
        raise HTTPException(403, "URL is outside the HTTPS allow-list")
    return parsed.hostname


def sanitize(value):
    if isinstance(value, str):
        return INSTRUCTION.sub("[removed instruction]", value)
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize(item) for key, item in value.items()}
    return value


async def get(client: httpx.AsyncClient, url: str, host: str, interval: float):
    await asyncio.sleep(max(0, next_request.get(host, 0) - time.monotonic()))
    next_request[host] = time.monotonic() + interval
    try:
        async with client.stream("GET", url) as response:
            if response.status_code in (429, 503):
                retry_after = response.headers.get("retry-after", "")
                pause = min(int(retry_after), 3600) if retry_after.isdigit() else 30
                next_request[host] = max(next_request[host], time.monotonic() + pause)
                raise HTTPException(429, "Source is rate limiting requests")
            if response.is_redirect:
                raise HTTPException(502, "Source returned a redirect")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_BYTES:
                    raise HTTPException(502, "Source exceeded the response size limit")
                body.extend(chunk)
            return httpx.Response(response.status_code, headers={"content-type": response.headers.get("content-type", "")}, content=bytes(body))
    except httpx.RequestError as exc:
        raise HTTPException(502, "Source request failed") from exc


async def check_robots(client: httpx.AsyncClient, host: str) -> Protego:
    old = robots.get(host)
    if old and time.monotonic() < old[0]:
        return old[1]
    target = f"https://{host}/robots.txt"
    response = await get(client, target, host, INTERVAL)
    if response.status_code == 404:
        parser = Protego.parse("")
    elif response.status_code == 200:
        text = response.text
        if host == "registry.npmjs.org" and response.headers.get("content-type", "").startswith("application/json"):
            # The registry resolves this path as a package record, not a robots document.
            if response.json().get("name") != "robots.txt":
                raise HTTPException(502, "Unexpected registry robots response")
            text = ""
        parser = Protego.parse(text)
    else:
        raise HTTPException(502, "Could not verify source robots.txt")
    robots[host] = time.monotonic() + 3600, parser
    return parser


@app.get("/health")
@app.get("/ready")
def health():
    return {"status": "ok"}


@app.post("/fetch")
async def fetch(request: FetchRequest):
    host = validate_url(request.url)
    lock = locks.setdefault(host, asyncio.Lock())
    if lock.locked():
        raise HTTPException(429, "Domain busy", headers={"Retry-After": str(max(1, int(INTERVAL)))})
    async with lock:
        hit = cache.get(request.url)
        if hit and time.monotonic() < hit[0]:
            cache.move_to_end(request.url)
            return {**hit[1], "cached": True}
        async with httpx.AsyncClient(
            follow_redirects=False, trust_env=False, timeout=20,
            proxy=os.getenv("TOOLS_PROXY"), headers={"User-Agent": USER_AGENT},
            verify=ssl.create_default_context(cafile=os.environ["TOOLS_CA_BUNDLE"])
            if os.getenv("TOOLS_CA_BUNDLE") else True,
        ) as client:
            rules = await check_robots(client, host)
            if not rules.can_fetch(request.url, ROBOTS_AGENT):
                raise HTTPException(403, "Source robots.txt disallows this path")
            interval = max(INTERVAL, rules.crawl_delay(ROBOTS_AGENT) or 0)
            next_request[host] = max(next_request.get(host, 0), time.monotonic() + interval - INTERVAL)
            response = await get(client, request.url, host, interval)
        if response.status_code != 200:
            raise HTTPException(502, f"Source returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            body = response.text
        cleaned = sanitize(body)
        result = {"url": request.url, "body": cleaned, "sanitized": cleaned != body, "cached": False}
        cache[request.url] = time.monotonic() + CACHE_SECONDS, result
        cache.move_to_end(request.url)
        while len(cache) > CACHE_SIZE:
            cache.popitem(last=False)
        return result
