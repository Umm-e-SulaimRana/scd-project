"""Check the student workflow through the deployed gateway."""
import argparse
import json
from uuid import uuid4

import httpx


def smoke(base_url):
    with httpx.Client(base_url=base_url, timeout=45, trust_env=False) as client:
        client.get("/ready").raise_for_status()
        credentials = {"email": f"smoke-{uuid4().hex}@example.test", "password": uuid4().hex}
        client.post("/auth/register", json=credentials).raise_for_status()
        client.post("/auth/login", json=credentials).raise_for_status()
        workflows = (
            ("validate", "Zqvra crystal ladder calibrator"),
            ("discover", "education tools"),
        )
        for workflow, query in workflows:
            started = client.post(f"/runs/{workflow}", json={"text": query, "effort": 20})
            path = "/runs/" + started.raise_for_status().json()["run_id"]
            stream = client.get(path + "/events").raise_for_status().text
            events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
            result = client.get(path).raise_for_status().json()
            if result["status"] != "completed" or not events or events[-1]["type"] != "done":
                raise RuntimeError(f"{workflow} did not complete: {events}")
            ideas = result["result"]["ideas"]
            if workflow == "validate":
                if not ideas or ideas[0]["verdict"]["verdict"] != "INSUFFICIENT EVIDENCE":
                    raise RuntimeError("Validation must abstain when evidence is insufficient")
                if not any(item["agent"] == "Knowledge Base" for item in events):
                    raise RuntimeError("Validation did not report evidence retrieval")
            elif not result["result"]["debate"]:
                raise RuntimeError("Discover returned no debate")
            print(f"{workflow}: completed, {len(ideas)} idea(s), {len(events)} progress events")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    smoke(parser.parse_args().base_url)
