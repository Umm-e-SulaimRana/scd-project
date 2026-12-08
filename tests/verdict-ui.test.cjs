const assert = require("node:assert/strict");
const fs = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
  }
  append(...children) { this.children.push(...children); }
  get options() { return this.children; }
  setAttribute(name, value) { this[name] = value; }
  descendants(tag) {
    return this.children.filter(child => child instanceof Element).flatMap(child => [
      ...(child.tag === tag ? [child] : []), ...child.descendants(tag),
    ]);
  }
}

function renderVerdict(evidence) {
  const controls = new Map();
  const context = vm.createContext({
    document: {
      createElement: tag => new Element(tag),
      querySelectorAll: () => [],
      querySelector(selector) {
        if (!controls.has(selector)) controls.set(selector, new Element("form"));
        return controls.get(selector);
      },
    },
    fetch: async () => { throw new Error("No session in component test"); },
  });
  vm.runInContext(fs.readFileSync("services/gateway/web/app.js", "utf8"), context);
  const parent = new Element("div");
  const display = vm.runInContext("showVerdict", context);
  display({
    title: "Campus planner", text: "Plan classes", id: "example",
    verdict: {
      verdict: "INSUFFICIENT EVIDENCE", reason: "Need independent evidence", version: 1,
      stability: "STABLE", confidence: 0, score: null, gates: {evidence: false},
      evidence: [evidence],
      scores: [{dimension: "demand_pain", score: null, evidence_ids: [evidence.evidence_id]}],
      weights: {demand_pain: 10}, what_would_make_go: [],
    },
  }, parent);
  return parent;
}

test("renders an abstention, evidence link and challenge action", () => {
  const parent = renderVerdict({evidence_id: "card#c0", source: "hackernews",
    url: "https://news.ycombinator.com/item?id=1", quote: "Class planning is manual"});
  const paragraphs = parent.descendants("p").map(node => node.textContent);
  assert.ok(paragraphs.includes("INSUFFICIENT EVIDENCE"));
  assert.ok(paragraphs.includes("Need independent evidence"));
  assert.ok(parent.descendants("td").some(node => node.textContent === "Abstained"));
  assert.equal(parent.descendants("a")[0].href, "https://news.ycombinator.com/item?id=1");
  assert.ok(parent.descendants("button").some(node => node.textContent === "Check challenge"));
});

test("omits unsafe citation URLs", () => {
  const parent = renderVerdict({evidence_id: "card#c0", source: "unknown",
    url: "javascript:void(0)", quote: "No safe link"});
  assert.equal(parent.descendants("a")[0].href, undefined);
});
