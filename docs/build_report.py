"""Build the submission PDF from the checkout and recorded verification runs."""
import json
import re
import sys
from collections import Counter
from html import escape
from io import BytesIO
from pathlib import Path

import yaml
from PIL import Image as Raster
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
REPO = "https://github.com/Umm-e-SulaimRana/scd-project"
C, W, N = "Completed and verified", "Written, not yet run", "Not completed"


def read_json(path):
    return json.loads((ROOT / path).read_text())


metrics = read_json("docs/evidence/report-v3-retrieval.json")
gates = read_json("docs/evidence/report-v3-gates.json")
config = read_json("config/verdict.json")
compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
workflow = yaml.safe_load((ROOT / ".github/workflows/pr-checks.yml").read_text())
scan_count = len(workflow["jobs"]["image-scans"]["strategy"]["matrix"]["include"])
cards = [json.loads(line) for line in (ROOT / "data/live-cards.jsonl").read_text().splitlines() if line]
sources = Counter(card["source"] for card in cards)
tests = re.findall(r"^(test_\w+) \(([^)]+)\) \.\.\. ok$",
                   (EVIDENCE / "report-v3-tests.txt").read_text(), re.M)
fixb = (EVIDENCE / "report-v3-fixb.txt").read_text()
challenge = re.search(r"Score before: ([\d.]+) +after: ([\d.]+)", fixb)
assert challenge
survivors = re.search(r"(\d+) idea\(s\) survived", fixb)
assert survivors
competitor = next(json.loads(line.split("debate: ", 1)[1])
                  for line in fixb.splitlines() if '"action": "objection"' in line)
gateway = next(doc for doc in yaml.safe_load_all((ROOT / "k8s/solo/gateway.yaml").read_text())
               if doc.get("kind") == "Deployment")
resources = gateway["spec"]["template"]["spec"]["containers"][0]["resources"]
coverage = []
for name, key in [("Niche tags", "niche_tags"), ("Problem", "problem"), ("Customer", "customer"), ("Stage", "stage")]:
    present = sum(bool(value) and str(value).strip().casefold() not in {"unknown", "n/a"}
                  for value in (card.get(key) for card in cards))
    missing = len(cards) - present
    coverage.append((name, present, f"{present / len(cards):.1%}", missing, f"{missing / len(cards):.1%}"))

INK = colors.HexColor("#192e36")
GREEN = colors.HexColor("#13584c")
LIGHT = colors.HexColor("#eef4f1")
fonts = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("Report", str(fonts / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("ReportBold", str(fonts / "DejaVuSans-Bold.ttf")))
styles = {
    name: ParagraphStyle(name, fontName=font, fontSize=size, leading=leading, spaceAfter=gap, textColor=INK)
    for name, font, size, leading, gap in [
        ("title", "ReportBold", 32, 38, 14), ("section", "ReportBold", 17, 21, 8),
        ("body", "Report", 9, 12, 5), ("sub", "ReportBold", 9, 11, 3),
        ("cell", "Report", 7.1, 9.1, 0), ("head", "ReportBold", 7.2, 9.1, 0),
    ]
}
story = []
table_id = 0


def paragraph(text, kind="body"):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles[kind])


def p(text, kind="body"):
    story.append(paragraph(text, kind))


def h(text):
    p(text, "section")


def page():
    story.append(PageBreak())


def table(caption, headers, rows, widths):
    global table_id
    table_id += 1
    p(f"Table {table_id}. {caption}", "sub")
    data = [[paragraph(item, "head") for item in headers]]
    data += [[paragraph(item, "cell") for item in row] for row in rows]
    grid = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    grid.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#cce1d8")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.3), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.3),
    ]))
    story.extend([grid, Spacer(1, 6)])


def diagram():
    drawing = Drawing(500, 106)
    boxes = [
        (0, 63, 75, "Browser", "M1 UI"),
        (91, 63, 207, "Gateway process", "M3 / M7–M9 / M11–M12"),
        (315, 63, 180, "KB / AgenticOps", "M6 search / M13 traces"),
        (91, 13, 112, "Postgres / Redis", "M2 profiles / cache"),
        (223, 13, 75, "Scouts", "M4 collect"),
        (315, 13, 81, "Tool Layer", "M5 fetch"),
        (412, 13, 83, "Public APIs", "3 sources"),
    ]
    for x, y, width, title, subtitle in boxes:
        drawing.add(Rect(x, y, width, 34, fillColor=LIGHT, strokeColor=GREEN, rx=3, ry=3))
        drawing.add(String(x + 6, y + 20, title, fontName="ReportBold", fontSize=8))
        drawing.add(String(x + 6, y + 8, subtitle, fontName="Report", fontSize=7))
    for x1, y1, x2, y2 in [(75, 80, 91, 80), (298, 80, 315, 80), (145, 63, 145, 47),
                            (255, 63, 255, 47), (298, 30, 315, 30), (396, 30, 412, 30)]:
        drawing.add(Line(x1, y1, x2, y2, strokeColor=GREEN))
        points = [x2, y2, x2 - 5, y2 - 3, x2 - 5, y2 + 3] if y1 == y2 else [
            x2, y2, x2 - 3, y2 + 5, x2 + 3, y2 + 5]
        drawing.add(Polygon(points, fillColor=GREEN, strokeColor=GREEN))
    return drawing


p("CS4032 SOFTWARE CONSTRUCTION AND DEVELOPMENT", "sub")
story.append(Spacer(1, 62))
p("Idea Go / No-Go", "title")
p("Semester project report", "section")
p("FAST-NUCES Islamabad")
p("Umm-e-Sulaim Rana | 24i-3062 | Solo project")
p("6 December 2026")
story.append(Paragraph(f'<link href="{REPO}" color="#13584c">{REPO}</link>', styles["body"]))
p("Submission baseline: GitHub main, merge commit c81617a (PR #8).")
page()
h("Contents")
table("Report navigation", ["Body page", "Section"], [
    (1, "1 Summary and architecture changes · 2 Modules and architecture"),
    (2, "3 Verdict design and tuning"),
    (3, "4 Knowledge base and retrieval"),
    (4, "5 Fine-tuning · 6 AgenticOps results"),
    (5, "7 Platform, CI and containerisation"),
    (6, "8 Known limits · AI usage and contribution"),
    (7, "9 Requirement traceability"),
    (8, "10 Test inventory"),
    ("Appendix", "Figures 2–20 and screenshot index"),
], [90, 410])
page()
h("1. Summary and changes from the architecture")
p("Project.pdf §§2–4 defines Discover and Validate. PR #1 adds the relevance cutoff and blocker gates. PR #2 adds citation-based challenge judging and a debate of up to 3 rounds. PR #8 adds verdict configuration, Ruff and image scans.")
p("The original Compose run has 7 services (Figure 19). PR #11 adds 6 workflow images and a kind deployment. GitHub Actions run 48124037222 exercised Validate and Discover, rolled out a gateway revision and restored the previous revision.")
h("2. Modules and architecture")
p("Figure 1. Original Compose runtime paths. The kind overlay in k8s/solo/ adds the workflow services listed below.", "sub")
story.append(diagram())
table("Modules and execution boundaries", ["Module", "Implementation / input → output", "Runtime"], [
    ("M1", "services/gateway/main.py: profile or idea → session, SSE, verdict, history", "Gateway container"),
    ("M2", "services/gateway/store.py: user/profile/idea data → persisted records; Redis cache", "Gateway + Postgres/Redis"),
    ("M3", "services/orchestrator/main.py: request → run state, decisions and events", "Separate kind Deployment"),
    ("M4", "services/scouts/main.py: source query → public records", "Scouts container"),
    ("M5", "services/tools/main.py: URL → filtered fetched content", "Tools container"),
    ("M6 / M6i", "services/kb/main.py: cards/query → indexed chunks or ranked citations", "KB container"),
    ("M7 / M8", "services/analyst/ and services/ideation/: corpus gaps → niche counts and proposed workflows", "Separate kind Deployment"),
    ("M9", "services/validators/main.py: idea/profile/citations → six scores", "Separate kind Deployment"),
    ("M10 / M10t", "services/scorer/ and jobs/finetune/: scoring/training scaffolds", "Model training not completed"),
    ("M11 / M12", "services/verdict/ and services/critic/: scores/evidence → verdict and citation review", "Separate kind Deployment"),
    ("M13", "services/agentops/main.py: trace events → recorded runs and metrics", "AgenticOps container"),
    ("M14", ".github/workflows/pr-checks.yml; Jenkinsfile; k8s/solo/", "CI, Compose and kind"),
], [63, 305, 132])
page()
h("3. Verdict design")
thresholds = config["thresholds"]
floor = config["evidence_floor"]
table("Gate rules and executed examples (docs/evidence/report-v3-gates.json)", ["Gate", "Rule in services/verdict/main.py", "Observed example"], [
    (label, rule, f"{gates[key]['input']} ({gates[key]['effort']} h): {gates[key]['verdict']}. {gates[key]['reason']}")
    for key, label, rule in [
        ("risk", "Risk", "A matched blocker returns NO-GO."),
        ("duplicate", "Duplicate", "A detected direct duplicate returns NO-GO."),
        ("evidence", "Evidence", f"At least {floor['n_sources']} sources across {floor['n_platforms']} platforms."),
        ("feasibility", "Feasibility", "Effort must fit available hours."),
    ]
], [63, 139, 298])
p("Risk and duplicate vetoes precede the evidence threshold (docs/decisions/004-gate-order.md). The scorer can abstain. A decisive gate failure can still return a named blocker.")
table("Configuration and rubrics", ["Design element", "Setting and source"], [
    ("Weight presets", "; ".join(f"{goal}: " + ", ".join(map(str, values)) for goal, values in config["weights"].items())),
    ("Score thresholds", f"T_go={thresholds['T_go']}, T_no={thresholds['T_no']}; first-five dimension floor={thresholds['floor']}."),
    ("Version and deployment", f"config/verdict.json version {config['version']}; returned as config_version. k8s/solo/kustomization.yaml generates the ConfigMap."),
    ("Rubrics", "rubrics/ defines demand/pain, competition, differentiation, feasibility, risk and learning. services/validators/main.py uses rules and evidence features."),
], [132, 368])
scores = [3.5, 2, 3, 4, 3.5, 4.5]
weights = config["weights"]["portfolio"]
base = sum(w * s for w, s in zip(weights, scores)) / 5
index = 3
loss = weights[index] * 0.2
shifted = [w - loss if i == index else w * (1 + loss / (100 - weights[index])) for i, w in enumerate(weights)]
alternate = sum(w * s for w, s in zip(shifted, scores)) / 5
p(f"Worked example (Project.pdf §5.4). Portfolio weights {weights} and scores {scores} give {base:.1f}. Reducing feasibility weight by 20% and redistributing it gives {alternate:.2f}. test_worked_example_and_borderline checks the verdict reversal.")
table("Tuning and before/after confusion matrices", ["Item", "Status", "Exact gap"], [
    ("Human-labelled tuning set", N, "No independent human verdict labels."),
    ("Before confusion matrix", N, "No baseline predictions against human labels."),
    ("After confusion matrix", N, "No calibrated rerun against a held-out human-labelled set."),
], [146, 95, 259])
page()
h("4. Knowledge base")
table("Snapshot coverage, computed from data/live-cards.jsonl", ["Source or field", "Present", "Present %", "Missing", "Missing %"], [
    (source, count, f"{count/len(cards):.1%} of cards", "—", "—") for source, count in sorted(sources.items())
] + [("Total cards", len(cards), "100%", "—", "—")] + coverage, [148, 77, 112, 72, 91])
p("services/kb/main.py deduplicates canonical URLs and chunks text into 120-word windows with a stride of 100 words. Scoring combines 40% similarity between hashed term vectors, 35% term overlap, and 25% discounted FTS5 rank.")
p(f"eval/live_retrieval.py ran {metrics['queries']} known-item queries. Recall@5 = {metrics['recall_at_5']:.2f}; MRR@5 = {metrics['mrr_at_5']:.3f}. Complete returned URLs are in docs/evidence/report-v3-retrieval.json.")
retrieval_rows = []
for i, row in enumerate(metrics["details"], 1):
    hits = [row["returned_urls"].index(url) + 1 for url in row["expected_urls"] if url in row["returned_urls"]]
    retrieval_rows.append((f"{i}. {row['query']}", "\n".join(row["expected_urls"]), min(hits) if hits else "—",
                           "Yes" if hits else "No", f"{row['reciprocal_rank_at_5']:.3f}"))
table("Known-item retrieval results", ["Query", "Expected URL", "Rank", "Hit", "RR"], retrieval_rows,
      [153, 235, 37, 34, 41])
page()
h("5. Fine-tuning")
table("Fine-tuning deliverables against Project_Guide.pdf §6", ["Deliverable", "Status", "Evidence or exact gap"], [
    ("Preparation, training and comparison scripts", W, "jobs/finetune/ uses shared v2 prompts. Synthetic split check held out 60 rows and shared zero idea IDs."),
    ("300 labelled examples and 60 human checks", N, "No reviewed dataset. Independent human review remains outstanding."),
    ("LoRA training run and hosted comparison", N, "No trained adapter or measured comparison."),
    ("Failure-case analysis", N, "No base, adapter and hosted outputs to compare."),
], [184, 98, 218])
h("6. AgenticOps results")
table("Trace, behaviour and budget evidence", ["Capability", "Status", "Evidence or exact gap"], [
    ("Trace and metrics", C, "services/agentops/main.py; test_run_trace_isolated_and_metrics_aggregate; docs/evidence/screenshots/08-agentops.png and 09-trace.png."),
    ("Ingestion drift", C, "docs/evidence/ingestion-drift.json; verdict-distribution drift not recorded."),
    ("Measured budget and model replay", N, "Figure 3 shows a simulated budget; no metered model spend or recorded model-call replay."),
    ("Nightly evaluation and production alerting", N, "Jenkinsfile schedules snapshot retrieval. No Jenkins execution recorded."),
], [150, 98, 252])
p("Fix B challenge. services/critic/main.py checks stored quotes for at least 2 shared relevant terms. Unsupported citations are removed and M11 reruns. A pasted excerpt alone does not lower a score. Each verified objection reduces the matching score by 0.5 and confidence by 0.1, capped at two objections per dimension.")
p(f"Local verify_fixb.py retained {challenge[1]} → {challenge[2]} after a four-word excerpt. Figure 17 records the student PC result. Figure 7 is a separate defended example. Student-reported pre-Fix-B result: 2.0 → 1.5; raw pre-fix log not recorded.")
p(f"Discover. services/orchestrator/main.py runs up to 3 corpus-seeded rounds and does not invent original ideas. The local education tools check retained {survivors[1]} PIVOT candidate with a competitor objection at {competitor['evidence_id']} (docs/evidence/report-v3-fixb.txt; Figures 6 and 17).")
table("Decision records", ["Record", "Decision", "Consequence"], [
    ("001-outbound-tools.md", "Route scouting through one fetch service", "M5 owns allow-list, robots rules and pacing."),
    ("002-retrieval.md", "Stable card and chunk IDs", "Repeat ingestion preserves citation keys."),
    ("003-trace-storage.md", "Separate trace persistence", "Per-run lookup and aggregate metrics."),
    ("004-gate-order.md", "Evaluate known blockers first", "NO-GO can precede thin-evidence abstention."),
], [132, 155, 213])
page()
h("7. Platform, pipeline and Kubernetes")
table("Pull requests on GitHub main", ["PR", "Change", "Evidence"], [
    ("#1", "Fix A: relevance cutoff, duplicate and risk gates", "Figure 11; merged"),
    ("#2", "Fix B: challenge and Discover", "Figure 10; merged in main ancestry"),
    ("#3–#4", "Decision 001 conflict exercise", "Figures 13–16"),
    ("#5–#7", "Decision title, demo captures and report/decision 004", "git log on main"),
    ("#8", "Fix C: config, Ruff, scans and gate", "Merge c81617a"),
    ("#11", "Workflow service deployment and verification", "GitHub Actions run 48124037222"),
], [60, 255, 185])
table("CI history and corrective changes", ["Run / result", "Observed issue", "Correction / provenance"], [
    ("47647817901 and Figure 8 / red", "Trivy tag unresolved; later critical Debian CVEs reported.", "Pin Trivy and upgrade gateway packages. Figure 9 shows a green #1 merge run."),
    ("Fix C initial / red (ID not recorded)", "Student reports critical OS findings in 5 application images plus Postgres and Redis.", "06a65b4 patches 6 additional Dockerfiles, excludes third-party images and adds the images gate."),
    ("47666388012 (#22) / green", "Tests, historical application image scans and images gate passed.", "GitHub Actions job summary on merge c81617a; Postgres and Redis excluded."),
], [130, 157, 213])
p(f"The current CI matrix contains {scan_count} application image definitions. Figure 12 records the protect-main ruleset. Student-reported settings require a PR with 0 approvals and tests/images checks, restrict deletions and block force pushes. PR #4 was initially blocked by a conflict in decision 001; Figures 13–15 show the conflict, editor and merge.")
sizes = {"gateway": 311, "kb": 224, "tools": 224, "scouts": 224, "agentops": 224}
table("Student Windows Compose run (Figures 18–20)", ["Service", "Image disk usage", "Status", "Published or internal port"], [
    (name, f"{sizes[name]} MB" if name in sizes else "Third-party image", "Up",
     ", ".join(service.get("ports", [])) or {"postgres": "5432/tcp", "redis": "6379/tcp"}.get(name, "8000/tcp internal"))
    for name, service in compose.items()
], [90, 104, 63, 243])
p("Student run: Docker 29.8.0 on Windows, 5 local image builds and 7 Compose services. The student stopped another container occupying port 8000. Figure 20 shows the resulting app sign-in screen at 127.0.0.1:8000.")
table("Deployment status and resource evidence", ["Deliverable", "Status", "Evidence or exact gap"], [
    ("Kubernetes overlay and gateway resources", W, f"k8s/solo/gateway.yaml requests {resources['requests']} and limits {resources['limits']}; measured sizing not recorded."),
    ("Cluster deployment, rollout and rollback", C, "Actions job 147682083936 deployed to kind, restored the snapshot, ran smoke tests, rolled out a revision and rolled it back."),
    ("NetworkPolicy and measured resources", N, "Manifests exist. Egress enforcement and measured sizing remain unverified."),
    ("Jenkins pipeline", W, "Jenkinsfile; 0 Jenkins runs."),
], [165, 98, 237])
page()
h("8. Known limits, next steps and contribution")
table("Known limits and next steps", ["Limit", "Impact", "Planned fix"], [
    ("Rule-based scorers; simulated budget", "No trained scoring or measured spend", "Collect labels, fit model and meter calls."),
    ("Known-item retrieval only", "Open-ended relevance unmeasured", "Judge a separate open-ended set."),
    (f"{coverage[0][3]} missing niche tags ({coverage[0][4]})", "Incomplete niche coverage", "Backfill and audit tags."),
    ("Interactive Discover state lives in the gateway", "A gateway restart loses active runs", "Persist run state before scaling replicas."),
    ("K8s lacks Postgres, Redis, vector store and Ingress", "Cluster parity absent", "Add workloads, persistent storage and routing."),
    ("Runtime checks in PR CI", "Deployment smoke tests cover two selected workflows", "Extend checks to cover egress policy and failure recovery."),
    ("Jenkins execution absent", "No green and failing Jenkins run evidence", "Run delivery on a configured Jenkins agent."),
    ("No fine-tuning, human labels or confusion matrices", "No model or calibration comparison", "Train and evaluate using independent labelled data."),
], [173, 148, 179])
table("AI usage and student actions", ["Task", "Tool", "What the student personally did and checked"], [
    ("Initial code base", "Codex", "Student reports generation in one session and subsequent verification (docs/ai-usage-log.md)."),
    ("Audit and fixes", "Claude", "Student reports step-by-step guidance and ran PC checks (Figure 17)."),
    ("Source control and container runs", "Git, GitHub, Docker", "Student ran Git/GitHub operations and all Docker runs (Figures 10–20)."),
], [135, 92, 273])
table("Contribution record", ["Contributor", "Contribution", "Signature"], [
    ("Umm-e-Sulaim Rana 24i-3062", "Solo project; instructor approval not obtained (docs/contribution.md).", "Unsigned"),
], [169, 251, 80])
p("Sources: Project.pdf §§1–6; Project_Guide.pdf §§2–11; GitHub PRs #1–#11 and Actions run 48124037222; docs/evidence/report-v3-*.{json,txt}; screenshot index.")
page()
h("9. Requirement traceability")
rows = [
    ("U1 • Stored editable profile changes recommendations", C, "Fig. 2; gateway/main.py", "Recommendation impact not separately measured."),
    ("U2 • Ranked ideas with verdict and short reason", C, "Fig. 6; verify_fixb.py", "Concepts derived from corpus."),
    ("U3 • Live agent, tool calls and spend", N, "orchestrator/main.py", "Metered spend absent."),
    ("U4 • State cost and wait before over-budget search", C, "Fig. 3; test_approval_question_sse_verdict_versions", "Cost is simulated."),
    ("U5 • Ask only result-changing questions, then verdict card", C, "Fig. 5; approval/question test", "Question usefulness not benchmarked."),
    ("U6 • Verdict, gates, six linked scores, weights, confidence, stability", C, "Fig. 5; gateway/web/app.js", "Two component tests in tests/verdict-ui.test.cjs."),
    ("U7 • Concrete GO change can produce engine-computed v2", C, "test_approval_question_sse_verdict_versions", "Current demo appendix has no v2 capture."),
    ("U8 • Re-check claim against evidence and defend/remove", C, "Figs. 7, 17; challenge tests", "Lexical support only."),
    ("U9 • Past ideas and versions; compare six dimensions", W, "gateway/main.py /compare", "Comparison verification not recorded."),
    ("U10 • Explain insufficient evidence without guessing", C, "Fig. 4; test_weak_overlaps_leave_validate_without_evidence", "Verified for supplied cases."),
    ("M1 • Runtime API address, login, rate limits, validation, component tests", N, "gateway/main.py; Fig. 2", "Two component tests pass. Gateway rate-limit verification remains open."),
    ("M2 • Migrations, profile/rubric-version cache keys, visible hits, layered backend", N, "gateway/store.py; migrations/", "Cache-hit UI and complete layering not verified."),
    ("M3 • Parallel agents, retries/timeouts, budget stop/ask, selective reruns, tracing", N, "orchestrator/main.py; Fig. 3", "Selective reruns and complete metered traces absent."),
    ("M4 • Scheduled/on-demand scouts, rate limits, failures, M5-only access", W, "scouts/main.py; k8s/evidence/", "CronJob and egress isolation unrun."),
    ("M5 • Connectors, allow-list, robots, cache, sanitiser and NetworkPolicy", N, "tools/main.py; tests/test_evidence.py", "NetworkPolicy unverified."),
    ("M6 • Hybrid reranked search, date/source/niche filters, citation IDs, freshness/coverage, 20 queries", C, "kb/main.py; Table 7", "Known-item relevance only."),
    ("M6i • Repeatable dedupe; ≥1,500 cards from ≥3 sources", C, "data/live-cards.jsonl; Table 6", "No unmet count or source target."),
    ("M7 • Named niches, monthly series and gaps for M8/M9", N, "analyst/main.py; Table 6", "Incomplete tags; gap and trend quality not measured."),
    ("M8 • Bounded debate, gap citations, drop defeated ideas", C, "Fig. 6; test_discover_caps_debate_and_drops_verified_duplicates_and_covered_gaps", "Corpus-seeded proposals."),
    ("M9 • Four parallel rubric scorers, features/model judgement, citations or abstain", N, "validators/main.py; rubrics/", "Model judgement absent."),
    ("M10 • 300 examples, 60 human checks, hosted fallback, 3-model comparison", N, "services/scorer/; Table 8", "Labels, trained model and comparison absent."),
    ("M10t • Repository data, training/eval scripts and documented commands", N, "jobs/finetune/; Table 8", "Dataset and recorded training run absent."),
    ("M11 • Deterministic ConfigMap rules and gate/edge/sensitivity/what-if tests", C, "config/verdict.json; k8s/solo/; Table 3", "ConfigMap mounted in the kind smoke workflow."),
    ("M12 • Claim/evidence check, injection defence, input rail, budget approval", N, "critic/main.py; tools/main.py; Fig. 7", "Lexical and simulated budget coverage only."),
    ("M13 • Run traces, budgets, registry, eval, drift and dashboard", N, "agentops/main.py; Table 9", "Metered budget and recorded model replay absent."),
    ("M14 • Protected main, PR CI, Jenkins, per-module images, K8s rollout/rollback", N, "Figs. 8–20; Table 14", "Kind rollout and rollback verified. Jenkins, policy enforcement and complete module separation remain open."),
]
table("Project.pdf §2 Done when and §4 Must have criteria", ["Requirement", "Status", "Evidence", "Exact gap"],
      rows, [181, 92, 107, 120])
page()
h("10. Test inventory")
p(f"python -m unittest discover -s tests -v recorded {len(tests)} passes (docs/evidence/report-v3-tests.txt). Figure 17 shows the student’s 19-test pre-Fix-C run.")
checks = {
    "test_disallowed_domain": "Rejects blocked domains",
    "test_robots_rate_limit_sanitization_and_cache": "Checks robots, rate limits, sanitisation and cache",
    "test_ingestion_retrieval_and_filters": "Ingest, search and filter retrieval",
    "test_connectors_normalize_public_records": "Normalises public records from connectors",
    "test_config_changes_threshold_and_gate_outputs": "Config changes verdict and evidence threshold",
    "test_worked_example_and_borderline": "Checks portfolio score and sensitivity",
    "test_gate_order_and_values": "Verifies gate priority and blockers",
    "test_threshold_floor_and_verified_skeptic_penalty": "Floor and verified-only penalty",
    "test_approval_question_sse_verdict_versions": "Approval, question, SSE and revision",
    "test_discover_cites_fixture_and_retrieves_ranked_ideas": "Returns cited ranked candidates",
    "test_challenge_defends_relevant_citation_without_penalty_or_revision": "Keeps score and version",
    "test_challenge_removes_unsupported_citation_and_recalculates": "Removes citation and recalculates",
    "test_discover_caps_debate_and_drops_verified_duplicates_and_covered_gaps": "Caps rounds and drops defeated ideas",
    "test_weak_overlaps_leave_validate_without_evidence": "Weak matches produce abstention",
    "test_search_rounds_up_short_query_overlap_and_returns_fewer_than_limit": "Short-query cutoff and result cap",
    "test_duplicate_title_blocks_validate_with_product_name_and_url": "Named product and URL trigger veto",
    "test_password_storage_blocks_validate_without_corpus_evidence": "Risk veto with thin evidence",
    "test_root_and_asset_routes": "Gateway root and static asset routes",
    "test_scores_overlap_with_skills_and_interests": "Learning score uses profile overlap",
    "test_run_trace_isolated_and_metrics_aggregate": "Isolates run trace and aggregates metrics",
}
table("Every test in the verbose run", ["Test name", "Checks"], [(name, checks[name]) for name, _ in tests], [331, 169])
table("Local verify_fixb.py execution", ["Case", "Result"], [
    ("Gibberish", gates["evidence"]["verdict"]),
    ("Known duplicate", gates["duplicate"]["verdict"]),
    ("Password storage", gates["risk"]["verdict"]),
    ("Four-word excerpt", f"{challenge[1]} → {challenge[2]}, defended"),
    ("education tools", f"{survivors[1]} PIVOT candidate; competitor evidence {competitor['evidence_id']}"),
], [165, 335])

screens = [
    ("screenshots-final/01-profile.png", "Saved profile and student preferences.", "U1, M1, M2"),
    ("screenshots-final/02-approval.png", "Approval prompt for deeper scouting, with simulated budget.", "U4, M3"),
    ("screenshots-final/03-gibberish-insufficient-evidence.png", "Gibberish receives INSUFFICIENT EVIDENCE.", "U10, M11"),
    ("screenshots-final/05-sensible-idea-pivot.png", "Rust MCP gateway idea receives PIVOT, score 66.0.", "U5, U6, M11"),
    ("screenshots-final/10-education-tools-open-debate.png", "Education tools debate with corpus IDs; no displayed proposal received GO.", "U2, M8"),
    ("screenshots-final/11-pasted-excerpt-challenge-api.png", "Cropped request excerpt and HTTP 200 defended response.", "U8, M12"),
    ("screenshots-ci/01-ci-red.png", "PR checks: images failed and tests passed.", "M14"),
    ("screenshots-ci/02-ci-green.png", "Actions run #5 after PR #1 merge, with tests and images passing.", "M14"),
    ("screenshots-ci/03-fixb-pr-checks-green.png", "Fix B PR #2 shows 2 successful checks.", "M14"),
    ("screenshots-ci/04-fixb-merged.png", "The capture shows Fix A PR #1 merged; its filename says Fix B.", "M14"),
    ("screenshots-ci/05-protect-main-ruleset.png", "GitHub protect-main ruleset settings page.", "M14"),
    ("screenshots-ci/06-conflict-before.png", "PR #4 checks passed, but a merge conflict blocks the PR.", "M14"),
    ("screenshots-ci/07-conflict-resolving.png", "GitHub conflict editor shows competing edits to decision 001.", "M14"),
    ("screenshots-ci/08-conflict-after.png", "PR #4 merged after updating the branch and passing 2 checks.", "M14"),
    ("screenshots-ci/09-conflict-a-merged.png", "Approach A merged as PR #3.", "M14"),
    ("screenshots-ci/10-verify-fixb-pass.png", "Student PowerShell shows 19 passing tests and Fix A/B verification output.", "U2, U8, U10, M11, M12"),
    ("screenshots-ci/11-docker-images.png", "docker images shows 5 application image disk-usage values.", "M14"),
    ("screenshots-ci/12-compose-ps.png", "docker compose ps lists 7 running services and ports.", "M14"),
    ("screenshots-ci/13-app-running-in-docker.png", "Gateway sign-in screen served at 127.0.0.1:8000.", "U1, M1, M14"),
]
expected = {path.relative_to(EVIDENCE).as_posix()
            for folder in ("screenshots-final", "screenshots-ci") for path in (EVIDENCE / folder).glob("*.png")}
assert expected == {path for path, _, _ in screens}
for number, (path, caption, requirement) in enumerate(screens, 2):
    page()
    h("Screenshot appendix")
    p(f"Figure {number}. {caption} Supports {requirement}.", "sub")
    with Raster.open(EVIDENCE / path) as original:
        if path.endswith("challenge-api.png"):
            left, right = 0, min(925, original.width)
            panels = [
                ("Request body", original.crop((left, 420, right, 595))),
                ("Server response", original.crop((left, 1170, right, 1440))),
            ]
        else:
            panels = [("", original.copy())]
    for label, image in panels:
        if label:
            p(label, "sub")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        buffer.seek(0)
        scale = min(500 / image.width, 630 / image.height)
        story.append(Image(buffer, width=image.width * scale, height=image.height * scale, hAlign="LEFT"))
        if label:
            story.append(Spacer(1, 10))
page()
h("Screenshot index")
table("Screenshot files and linked requirement rows", ["Figure", "File (docs/evidence/)", "What it shows", "Requirement"], [
    (number, path, caption, requirement) for number, (path, caption, requirement) in enumerate(screens, 2)
], [38, 170, 203, 89])
p("scripts/capture_demo.py captured Figures 2–3 and timed out at the clarification field. A separate Chromium run captured Figures 4–7. Figure 7 shows two crops of the original API screenshot. A Fix B merge screenshot is not recorded; Figure 11 shows Fix A.")


def footer(canvas, document):
    canvas.setFillColor(GREEN)
    canvas.setFont("Report", 8)
    canvas.drawString(45, 812, "CS4032 | Idea Go / No-Go")
    canvas.drawRightString(550, 812, "Umm-e-Sulaim Rana | 24i-3062")
    canvas.drawRightString(550, 28, str(document.page))


SimpleDocTemplate(sys.argv[1], pagesize=(595.28, 841.89), leftMargin=45, rightMargin=45,
                  topMargin=45, bottomMargin=42, title="Idea Go / No-Go: Semester Project",
                  author="Umm-e-Sulaim Rana").build(story, onFirstPage=footer, onLaterPages=footer)
