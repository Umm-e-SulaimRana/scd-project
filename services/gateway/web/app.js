const get = selector => document.querySelector(selector);
const fields = form => Object.fromEntries(new FormData(form));
const notice = message => { get("#notice").textContent = message; };
const make = (tag, text) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};
const label = value => value.replaceAll("_", " ");
async function api(path, method = "GET", data) {
  const response = await fetch(path, {method, headers: {"Content-Type": "application/json"},
    body: data === undefined ? undefined : JSON.stringify(data)});
  const payload = await response.json();
  if (!response.ok) throw Error(typeof payload.detail === "string" ? payload.detail : "Check the entered values.");
  return payload;
}
const guard = fn => async event => {
  try { await fn(event); } catch (error) { notice(error.message); }
};
async function openWorkspace() {
  const profile = await api("/profile");
  get("#auth").hidden = true;
  get("#workspace").hidden = false;
  for (const [name, value] of Object.entries(profile)) {
    get("#profile-form").elements[name].value = Array.isArray(value) ? value.join(", ") : value;
  }
}
get("#auth-form").onsubmit = guard(async event => {
  event.preventDefault();
  await api("/auth/login", "POST", fields(event.target));
  await openWorkspace();
  notice("");
});
get("#register").onclick = guard(async () => {
  const form = get("#auth-form");
  if (!form.reportValidity()) return;
  const values = fields(form);
  await api("/auth/register", "POST", values);
  await api("/auth/login", "POST", values);
  await openWorkspace();
});
get("#profile-form").onsubmit = guard(async event => {
  event.preventDefault();
  const data = fields(event.target);
  for (const name of ["skills", "interests"]) data[name] = data[name].split(",").map(x => x.trim()).filter(Boolean);
  for (const name of ["hours_per_week", "weeks_available", "team_size"]) data[name] = Number(data[name]);
  await api("/profile", "PUT", data);
  notice("Profile saved.");
});
for (const tab of document.querySelectorAll(".tab")) {
  tab.onclick = guard(async () => {
    for (const item of document.querySelectorAll(".tab")) {
      const selected = item === tab;
      get("#" + item.dataset.page).hidden = !selected;
      if (selected) item.setAttribute("aria-current", "page"); else item.removeAttribute("aria-current");
    }
    notice("");
    if (tab.dataset.page === "history") await loadHistory();
  });
}
function addAction(parent, title, fn) {
  const button = make("button", title);
  button.type = "button";
  button.onclick = guard(fn);
  parent.append(button);
}
function showVerdict(idea, parent) {
  const card = make("article");
  card.className = "verdict";
  const v = idea.verdict;
  const badge = make("p", v.verdict);
  badge.className = "badge";
  card.append(make("h2", idea.title), badge, make("p", v.reason),
    make("small", `Version ${v.version} · ${v.stability} · Confidence ${Math.round(v.confidence * 100)}%`));
  if (v.score !== null) card.append(make("p", `Weighted score ${v.score} / 100`));
  const gates = make("p", Object.entries(v.gates).map(([k, value]) => `${k}: ${value ? "pass" : "fail"}`).join(" · "));
  card.append(gates);
  const table = make("table");
  const header = make("tr");
  for (const heading of ["Dimension", "Score", "Weight", "Evidence"]) header.append(make("th", heading));
  table.append(header);
  const evidence = new Map(v.evidence.map(item => [item.evidence_id, item]));
  for (const score of v.scores) {
    const row = make("tr");
    row.append(make("td", label(score.dimension)), make("td", score.score ?? "Abstained"),
      make("td", v.weights[score.dimension] + "%"));
    const sources = make("td");
    for (const id of score.evidence_ids) {
      const item = evidence.get(id);
      if (!item) continue;
      const link = make("a", item.source);
      if (/^https?:\/\//.test(item.url)) link.href = item.url;
      link.title = item.quote;
      link.rel = "noopener noreferrer";
      link.target = "_blank";
      sources.append(link, " ");
    }
    row.append(sources);
    table.append(row);
  }
  card.append(table);
  const whatIf = make("details");
  whatIf.append(make("summary", "What if I change the idea?"));
  for (const change of v.what_would_make_go) whatIf.append(make("p", change.change));
  const edit = make("textarea");
  edit.value = idea.text;
  edit.setAttribute("aria-label", "Revised idea");
  whatIf.append(edit);
  addAction(whatIf, "Validate revised version", async () => {
    const revised = await api(`/ideas/${idea.id}/whatif`, "POST", {text: edit.value});
    const container = make("div"); showVerdict(revised, container); card.replaceWith(container.firstChild);
  });
  card.append(whatIf);
  const challenge = make("details");
  challenge.append(make("summary", "Challenge a claim"));
  const selection = make("select");
  selection.setAttribute("aria-label", "Claim citation");
  for (const score of v.scores) for (const id of score.evidence_ids) {
    const option = make("option", `${label(score.dimension)} · ${id}`);
    option.value = JSON.stringify([score.dimension, id]);
    selection.append(option);
  }
  challenge.append(selection);
  if (selection.options.length) addAction(challenge, "Check challenge", async () => {
    const [dimension, evidence_id] = JSON.parse(selection.value);
    const result = await api(`/ideas/${idea.id}/challenge`, "POST", {dimension, evidence_id});
    notice(result.reason);
    if (result.idea) { const box = make("div"); showVerdict(result.idea, box); card.replaceWith(box.firstChild); }
  });
  card.append(challenge);
  parent.append(card);
}
let eventSource;
get("#run-form").onsubmit = guard(async event => {
  event.preventDefault();
  if (eventSource) eventSource.close();
  const values = fields(event.target);
  const run = await api("/runs/" + values.workflow, "POST", {
    text: values.text, effort: values.effort ? Number(values.effort) : null, deep_search: values.deep_search === "on",
  });
  const root = "/runs/" + run.run_id;
  for (const target of ["#activity", "#results", "#prompt"]) get(target).replaceChildren();
  notice("");
  const source = new EventSource(root + "/events");
  eventSource = source;
  source.onmessage = guard(async message => {
    const event = JSON.parse(message.data);
    get("#activity").append(make("li", `${event.agent} · ${label(event.type)} · $${event.cost_usd_total.toFixed(2)}`));
    const prompt = get("#prompt");
    if (event.type === "approval_needed") {
      prompt.replaceChildren(make("p", `Estimated $${event.detail.estimated_cost}; budget $${event.detail.budget}.`));
      for (const approved of [true, false]) addAction(prompt, approved ? "Approve" : "Decline", async () => {
        await api(root + "/approve", "POST", {approved}); prompt.replaceChildren();
      });
    }
    if (event.type === "question") {
      const hours = make("input");
      hours.type = "number";
      hours.setAttribute("aria-label", "Clarification hours");
      prompt.replaceChildren(make("p", event.detail.question), hours);
      addAction(prompt, "Answer", async () => {
        await api(root + "/answer", "POST", {effort: Number(hours.value)}); prompt.replaceChildren();
      });
    }
    if (event.type === "done" || event.type === "error") {
      source.close(); prompt.replaceChildren();
      const completed = await api(root);
      const ideas = completed.result?.ideas ?? [];
      if (completed.status === "failed") notice("The run failed. Check AgenticOps for details.");
      else if (!ideas.length) notice("No evidence-backed ideas were found for this niche.");
      if (completed.result?.debate?.length) {
        const debate = make("details");
        debate.append(make("summary", "Discover debate"));
        for (const entry of completed.result.debate) {
          const detail = [entry.claim ?? label(entry.action ?? ""), entry.evidence_id,
            entry.evidence_ids?.join(", ")].filter(Boolean).join(" · ");
          debate.append(make("p", `Round ${entry.round} · ${entry.agent} · ${detail}`));
        }
        get("#results").append(debate);
      }
      for (const idea of ideas) showVerdict(idea, get("#results"));
    }
  });
});
async function loadHistory() {
  const ideas = await api("/ideas");
  const past = get("#past");
  past.replaceChildren();
  const unique = new Map();
  for (const idea of ideas) {
    past.append(make("p", `${idea.title} · v${idea.verdict.version} · ${idea.verdict.verdict}`));
    if (!unique.has(idea.id)) unique.set(idea.id, idea.title);
  }
  for (const select of get("#compare-form").querySelectorAll("select")) {
    select.replaceChildren();
    for (const [id, title] of unique) { const option = make("option", title); option.value = id; select.append(option); }
  }
}
get("#compare-form").onsubmit = guard(async event => {
  event.preventDefault();
  const values = fields(event.target);
  if (!values.left || !values.right || values.left === values.right) throw Error("Pick two different ideas.");
  const comparison = await api("/compare?" + new URLSearchParams(values));
  const root = get("#comparison");
  root.replaceChildren();
  for (const idea of comparison.ideas) showVerdict(idea, root);
});
openWorkspace().catch(() => {});
