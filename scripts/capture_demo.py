"""Capture a local browser run using the actual gateway and knowledge base."""
import argparse
import json
import re
import secrets
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def start(page, text, hours="", deep=False, workflow="validate"):
    page.locator('[name="workflow"]').select_option(workflow)
    page.locator('[name="text"]').fill(text)
    page.locator('[name="effort"]').fill(hours)
    page.locator('[name="deep_search"]').set_checked(deep)
    page.get_by_role("button", name="Start run").click()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live-query")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1360, "height": 980})
        captions = {}
        def capture(name, caption):
            page.screenshot(path=args.output / (name + ".png"), full_page=True)
            captions[name] = caption
        page.goto("http://127.0.0.1:8000")
        page.get_by_label("Email").fill(f"verification-{secrets.token_hex(5)}@example.invalid")
        page.get_by_label("Password").fill(secrets.token_urlsafe(24))
        page.get_by_role("button", name="Create account").click()
        page.get_by_role("button", name="Profile").click()
        page.get_by_label("Skills").fill("Python, SQL, web development")
        page.get_by_label("Interests").fill("Education, accessibility")
        page.get_by_role("button", name="Save profile").click()
        expect(page.get_by_role("status").last).to_have_text("Profile saved.")
        capture("01-profile", "Profile saved through the local application.")
        page.get_by_role("button", name="Workspace").click()
        start(page, "Zqvra crystal ladder calibrator", deep=True)
        expect(page.get_by_role("button", name="Decline", exact=True)).to_be_visible()
        capture("02-approval", "The live run pauses for approval before deeper scouting.")
        page.get_by_role("button", name="Decline", exact=True).click()
        page.get_by_label("Clarification hours").fill("24")
        page.get_by_role("button", name="Answer", exact=True).click()
        expect(page.get_by_text("INSUFFICIENT EVIDENCE", exact=True)).to_be_visible()
        capture("03-insufficient-evidence", "The actual verdict engine abstains when independent evidence is missing.")
        page.get_by_text("What if I change the idea?").click()
        page.get_by_label("Revised idea").fill("Zqvra crystal ladder calibration tool for one workshop")
        page.get_by_role("button", name="Validate revised version").click()
        expect(page.get_by_text(re.compile("Version 2"))).to_be_visible()
        capture("04-version-two", "The edited idea was revalidated and persisted as version 2.")
        if args.live_query:
            start(page, args.live_query, "24")
            expect(page.locator("#results").get_by_role("heading", name=args.live_query, exact=True)).to_be_visible(timeout=30000)
            capture("05-live-verdict", "Validate run against the local index of publicly retrieved records.")
            article = page.locator("#results article").first
            sources = article.locator("table a")
            if sources.count():
                excerpt = " ".join((sources.first.get_attribute("title") or "").split()[:10])
                article.get_by_text("Challenge a claim").click()
                article.get_by_label("Quoted excerpt").fill(excerpt)
                article.get_by_role("button", name="Check challenge").click()
                expect(page.get_by_text("Verified quoted excerpt.")).to_be_visible()
                capture("05b-challenge", "Critic verified an exact excerpt from an actual cited public record.")
            start(page, args.live_query, "24", workflow="discover")
            try:
                expect(page.locator("#results").get_by_role("heading", name=re.compile("assistant:")).first).to_be_visible(timeout=20000)
            except AssertionError:
                expect(page.get_by_text("No evidence-backed ideas were found for this niche.")).to_be_visible()
            capture("06-live-discover", "Discover run against the public-source index.")
        page.get_by_role("button", name="History").click()
        expect(page.locator("#past p").first).to_be_visible()
        capture("07-history", "Persisted idea versions loaded through the signed-in history view.")
        page.goto("http://127.0.0.1:8013/dashboard")
        expect(page.get_by_text("Trace events")).to_be_visible()
        capture("08-agentops", "AgenticOps dashboard shows statistics from recorded workflow events.")
        gateway = page.request.get("http://127.0.0.1:8000/ideas")
        ideas = gateway.json()
        run_id = ideas[-1]["verdict"]["run_id"]
        page.goto(f"http://127.0.0.1:8013/runs/{run_id}/trace")
        expect(page.get_by_text("Orchestrator", exact=False).first).to_be_visible()
        capture("09-trace", "AgenticOps recorded the event sequence for an actual Gateway run.")
        (args.output / "captions.json").write_text(json.dumps(captions, indent=2) + "\n")
        browser.close()


if __name__ == "__main__":
    main()
