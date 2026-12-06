"""Render the verified solo project report and screenshot appendix."""
import json
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
metrics = json.loads((EVIDENCE / "live-retrieval.json").read_text())
drift = json.loads((EVIDENCE / "ingestion-drift.json").read_text())
screens = EVIDENCE / "screenshots"
captions = json.loads((screens / "captions.json").read_text())
ink = colors.HexColor("#202F36")
accent = colors.HexColor("#146255")
soft = colors.HexColor("#EEF5F1")
line = colors.HexColor("#CCDAD3")
fonts = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("ReportSans", str(fonts / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("ReportSans-Bold", str(fonts / "DejaVuSans-Bold.ttf")))
style = getSampleStyleSheet()
style.add(ParagraphStyle(name="Cover", fontName="ReportSans-Bold", fontSize=36, leading=40, textColor=ink))
style.add(ParagraphStyle(name="Section", fontName="ReportSans-Bold", fontSize=21, leading=24, textColor=ink, spaceAfter=13))
style.add(ParagraphStyle(name="Copy", fontName="ReportSans", fontSize=10.2, leading=15, textColor=ink, spaceAfter=9))
style.add(ParagraphStyle(name="Label", fontName="ReportSans-Bold", fontSize=10, leading=13, textColor=accent, spaceAfter=8))
style.add(ParagraphStyle(name="Cell", fontName="ReportSans", fontSize=9.3, leading=13, textColor=ink, alignment=TA_LEFT))
style.add(ParagraphStyle(name="TableHeader", fontName="ReportSans-Bold", fontSize=9.3, leading=13, textColor=colors.white))
story = []


def paragraph(text, kind="Copy"):
    return Paragraph(text, style[kind])


def table(rows, widths):
    items = [[paragraph(value, "TableHeader" if index == 0 else "Cell") for value in row]
             for index, row in enumerate(rows)]
    result = Table(items, colWidths=widths, hAlign="LEFT", repeatRows=1)
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), accent), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, soft]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, -1), (-1, -1), 0.5, line),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return result


def add(text, kind="Copy"):
    story.append(paragraph(text, kind))


def section(kicker, title):
    add(kicker, "Label")
    add(title, "Section")


def draw_footer(canvas, document):
    canvas.setStrokeColor(line)
    canvas.line(49, 43, 546, 43)
    canvas.setFont("ReportSans", 8)
    canvas.setFillColor(ink)
    canvas.drawString(49, 29, "CS4032 Software Construction and Development  |  Umm-e-Sulaim Rana")
    canvas.drawRightString(546, 29, f"{document.page:02d}")


add("CS4032 SEMESTER PROJECT  /  SOLO IMPLEMENTATION", "Label")
add("Idea Go / No-Go", "Cover")
story.append(Spacer(1, 16))
add("Umm-e-Sulaim Rana  |  24i-3062  |  6 December 2026")
add("The application helps a student decide what to build. Discover proposes concepts from the evidence index. Validate accepts a student idea and shows the verdict, resource constraints, weighted dimensions, confidence and citations.")
story.append(table([
    ["Verified locally", "Observed result"],
    ["Public evidence corpus", f"{metrics['corpus']['total']:,} cards across Hacker News, GitHub and npm"],
    ["Known-item retrieval", f"{metrics['queries']} queries, Recall@5 {metrics['recall_at_5']:.2f}, MRR@5 {metrics['mrr_at_5']:.2f}"],
    ["Application verification", "Register, profile, approval, clarification, Discover, Validate, challenge, versioning, history and trace"],
    ["Implementation status", "Local system verified. Model training and external delivery evidence remain open."],
], [155, 342]))
story.append(Spacer(1, 20))
add("Architecture", "Section")
story.append(table([
    ["Layer", "Responsibilities"],
    ["Gateway and storage", "Browser UI, authentication, profile, version history and comparison. SQLite was used in the verified local run. Postgres migrations and Redis scoring cache are supplied for Compose."],
    ["Workflow supervisor", "State transitions for runs, approval and clarification. KB retrieval, niche analysis and ideation feed the four scoring groups and deterministic verdict engine."],
    ["Evidence pipeline", "Scouts reach public APIs through the Tool Layer. Normalized cards enter the knowledge base. Stable card and chunk IDs feed validators and the critic."],
    ["Operations and platform", "Per-run events, metrics and screenshot evidence. Dockerfiles, PR checks, Jenkins definition, kind deployment scripts and namespace egress policy are supplied."],
], [133, 364]))
story.append(PageBreak())
section("WORKFLOWS AND VERDICT", "How the decision is computed")
add("The validation workflow retrieves evidence, runs four scoring groups, then sends six dimensions to M11. A missing citation causes abstention. Scores in the local run were produced by versioned rules and computed evidence features.")
story.append(table([
    ["Gate", "Decision when the gate fails"],
    ["Evidence", "INSUFFICIENT EVIDENCE. Require at least three cited records across two platforms."],
    ["Feasibility", "NO-GO. Name the hours gap against the student's capacity."],
    ["Risk", "NO-GO. Name any supplied blocker. Automatic blocker detection is still limited."],
    ["Duplicate", "NO-GO for a reported direct duplicate unless differentiation reaches 3."],
], [125, 372]))
story.append(Spacer(1, 11))
add("When all gates pass, scores are weighted by the student's goal and divided by five. GO starts at 70, with a 1.5 floor across the first five dimensions. NO-GO is below 50 and the remaining scored results are PIVOT. A confidence below 0.5 or an abstained dimension produces INSUFFICIENT EVIDENCE.")
add("A challenge requires an exact excerpt linked to the dimension. An accepted challenge lowers its score by 0.5, capped at one point, and confidence by 0.1 per accepted objection. The critic verifies citation and excerpt matching. Semantic objection adjudication remains incomplete.")
add("Worked example", "Label")
add("Portfolio weights of 15, 15, 15, 25, 10 and 20 and scores of 3.5, 2, 3, 4, 3.5 and 4.5 produce 70.5. Reducing the feasibility weight by 20% and redistributing it proportionally reduces the score to 69.87, which yields PIVOT. The unperturbed card is GO, BORDERLINE.")
add("Threshold verification", "Label")
add("The test suite checks the worked example, evidence precedence, effort and risk failures, the duplicate rule, threshold boundaries, floor and challenge penalties. A before-and-after confusion matrix would require an independent labelled verdict set. That calibration was not run.")
story.append(PageBreak())
section("KNOWLEDGE BASE AND OPERATIONS", "Live data and measured retrieval")
source_rows = [["Public source", "Snapshot cards", "Record type"]]
for source, title, description in [("github", "GitHub REST", "Public repository metadata"),
                                   ("npm", "npm registry", "Public package metadata"),
                                   ("hackernews", "Hacker News Firebase", "Public Show HN items")]:
    source_rows.append([title, str(metrics["corpus"]["sources"][source]), description])
story.append(table(source_rows, [159, 94, 244]))
story.append(Spacer(1, 13))
add("The index deduplicates canonical URLs and chunks normalized text. Retrieval blends SQLite FTS5 ranking, hashed term-vector similarity and term overlap. A versioned snapshot supports repeatable reloads. Cross-platform independence is approximated by distinct record URLs and platforms.")
add("Twenty hand-written known-item queries were derived from this public corpus. One expected URL was recorded for each query. The expected URL was returned first for all 20 queries in the frozen snapshot. This estimates known-item lookup on selected records. Broad relevance and independent judgement of all returned results remain unmeasured.")
add(f"Between the first and second observations, the corpus grew from {drift['initial_cards']:,} to {drift['later_cards']:,} cards. GitHub added {drift['source_count_deltas'].get('github', 0)} and npm added {drift['source_count_deltas'].get('npm', 0)}. Recall@5 stayed at {drift['recall_at_5_after']:.2f} on the selected queries.")
add("AgenticOps", "Label")
add("The browser walkthrough exercised real workflow transitions, event streaming and trace persistence. The dashboard shows event counts and measured latencies for recorded tool and scorer operations. Local calls incurred no metered model charges. The approval screen shows the configured planning estimate.")
add("Model training and comparison", "Label")
add("The repository includes the LoRA training scaffold, /score endpoint, hosted fallback and comparison harness. The minimum 300 labelled examples and 60 human checks, training run, held-out comparison and failure-case analysis still need to be completed. No model performance values are reported.")
story.append(PageBreak())
section("PLATFORM AND SUBMISSION", "Deployment inputs and outstanding evidence")
story.append(table([
    ["Deliverable", "Status and evidence"],
    ["Docker and Compose", "Image definitions and Compose configuration are included. No successful image build or Compose startup was observed in the available workspace."],
    ["CI and Jenkins", "PR checks and a Jenkinsfile are provided. GitHub returned a 403 write error. Required checks, CI runs, Jenkins runs and the merge-conflict PR remain unverified."],
    ["Kubernetes", "Manifests include probes, starting resource settings, persistent claims, ingestion scheduling and egress NetworkPolicy. A live rollout, rollback, resource measurement and network test are pending."],
    ["Workflow evidence", "The appendix shows browser captures from local services, including one run against the live corpus."],
    ["Individual contribution", "AI usage and decision records are included. The contribution record is unsigned. Course staff must confirm any solo exception for the required partner review and signatures."],
], [133, 364]))
story.append(Spacer(1, 12))
add("Implementation limits", "Label")
add("The local system uses one gateway worker and keeps active workflow state in memory. Scorer rules approximate decision signals. The niche and gap analyst uses tags and lightweight heuristics. Production authentication, semantic gap validation, persistent workflow recovery and distributed scaling require additional work.")
add("Project references", "Label")
add("CS4032 Semester Project Description and companion Guide. The submitted source snapshot and evaluation JSON retain the public record URLs used to verify retrieval.")
for name, caption in captions.items():
    story.append(PageBreak())
    section("SCREENSHOT APPENDIX", name.split("-", 1)[1].replace("-", " ").title())
    add(caption)
    path = screens / f"{name}.png"
    width, height = ImageReader(str(path)).getSize()
    scale = min(497 / width, 580 / height)
    story.append(Image(str(path), width=width * scale, height=height * scale, hAlign="LEFT"))
document = SimpleDocTemplate(sys.argv[1], pagesize=(595.28, 841.89), rightMargin=49, leftMargin=49,
                             topMargin=48, bottomMargin=58, title="Idea Go / No-Go - Solo Project",
                             author="Umm-e-Sulaim Rana")
document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
