"use strict";

const byId = (id) => document.getElementById(id);
const theme = byId("theme");
const runButtons = byId("runs");
const filter = byId("filter");
const sourceRows = byId("source-rows");
const inspector = byId("inspector");
const notice = byId("notice");
const runs = new Map();

const sourceNames = new Map([
  ["housing-alloc", "Housing allocation"],
  ["it-status", "IT status"],
  ["library-hours", "Library opening hours"],
  ["welfare-dropin", "Welfare drop-in"],
]);
const runNames = new Map([
  ["baseline", "Baseline"], ["control", "Control"], ["mixed", "Mixed run"], ["opened", "Opened trace"],
]);
const outcomes = new Map([
  ["review_candidate_committed", ["Changed", "changed"]],
  ["review_candidate_duplicate", ["Change already queued", "changed"]],
  ["unchanged", ["Unchanged", "unchanged"]],
  ["baseline_recorded", ["Baseline recorded", "baseline"]],
  ["source_error", ["Unavailable", "unverified"]],
  ["injection_rejected", ["Rejected untrusted text", "unverified"]],
  ["stop_signal", ["Stopped", "unverified"]],
  ["not_checked", ["Not checked", "unverified"]],
  ["duplicate_source_id", ["Duplicate source ID", "unverified"]],
]);
const filterNames = new Map([
  ["changed", "Changed"],
  ["unchanged", "Unchanged"],
  ["baseline", "Baseline recorded"],
  ["unverified", "Needs attention"],
]);

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", day: "2-digit", month: "short", year: "numeric",
});
const timeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

let activeRun;
let rows = [];
let selectedSource;

function textElement(tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}

function sourceName(id) {
  return sourceNames.get(id) ?? id.replaceAll("-", " ").replace(/^./u, (char) => char.toUpperCase());
}

function dateParts(value) {
  if (typeof value !== "string" || !value) return ["—"];
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return [value];
  const instant = new Date(value);
  if (Number.isNaN(instant.valueOf())) return [value];
  return [dateFormat.format(instant), timeFormat.format(instant) + " UTC"];
}

function count(value) {
  return Number.isSafeInteger(value) && value >= 0 ? String(value).padStart(2, "0") : "—";
}

function setNotice(message) {
  notice.textContent = message;
  notice.hidden = !message;
}

function validateTrace(trace) {
  if (!trace || trace.schema_version !== 1 || typeof trace.run_id !== "string" ||
      !Array.isArray(trace.events) ||
      !trace.events.every((event) => event && typeof event.type === "string")) {
    throw new Error("Select a version 1 JSON trace exported by the Agentware audit runner.");
  }
  return trace;
}

function traceRows(trace) {
  const sources = new Map();
  for (const event of trace.events) {
    if (typeof event.source_id !== "string" || !event.source_id) continue;
    sources.set(event.source_id, { id: event.source_id, event, outcome: event.type });
  }
  const unverified = trace.coverage?.unverified_sources;
  if (Array.isArray(unverified)) {
    for (const item of unverified) {
      if (typeof item?.source_id !== "string" || !item.source_id) continue;
      const source = sources.get(item.source_id);
      if (source && item.reason !== "duplicate_source_id") continue;
      sources.set(item.source_id, {
        id: item.source_id,
        event: source?.event,
        outcome: item.reason,
      });
    }
  }
  return [...sources.values()].map((source) => {
    const [label, tone] = outcomes.get(source.outcome) ?? ["Unknown outcome", "unverified"];
    return { ...source, name: sourceName(source.id), label, tone };
  }).sort((left, right) => left.name.localeCompare(right.name));
}

function renderCoverage(trace) {
  const coverage = trace.coverage;
  const unverified = Array.isArray(coverage?.unverified_sources) ? coverage.unverified_sources.length : 0;
  let status = ["Coverage unavailable", "This trace has no coverage summary.", "•", "neutral"];
  if (coverage?.verdict === "incomplete") {
    const description = unverified === 1 ? "1 source could not be verified."
      : unverified > 1 ? `${unverified} sources could not be verified.`
      : "No sources were available to compare.";
    status = ["Incomplete coverage", description, "⚠", "warning"];
  } else if (coverage?.verdict === "no_changes") {
    status = ["No changes detected", "Every source matched its previous snapshot.", "✓", "good"];
  } else if (coverage?.verdict === "changes_detected") {
    status = ["Changes detected", "Every source was compared.", "✓", "good"];
  }
  if (trace.status === "stopped") {
    status = ["Audit stopped", "Only completed comparisons are included.", "⚠", "warning"];
  }
  const [title, description, icon, tone] = status;
  byId("coverage-title").textContent = title;
  byId("coverage-description").textContent = description;
  byId("coverage-icon").textContent = icon;
  byId("coverage-icon").dataset.tone = tone;
  byId("compared").textContent = coverage
    ? count(coverage.compared_sources) + " / " + count(coverage.expected_sources) : "—";
  byId("changed").textContent = count(coverage?.changed_sources);
  byId("queue-count").textContent = count(trace.queue_count_after);
}

function renderRunButtons() {
  runButtons.replaceChildren();
  for (const id of runs.keys()) {
    const button = textElement("button", runNames.get(id));
    button.type = "button";
    button.dataset.run = id;
    button.setAttribute("aria-pressed", String(id === activeRun));
    button.addEventListener("click", () => showRun(id));
    runButtons.append(button);
  }
  runButtons.hidden = runs.size < 2;
}

function showRun(id) {
  activeRun = id;
  const trace = runs.get(id);
  rows = traceRows(trace);
  selectedSource = undefined;
  for (const button of runButtons.children) {
    button.setAttribute("aria-pressed", String(button.dataset.run === id));
  }
  renderCoverage(trace);
  filter.replaceChildren(new Option("All outcomes", "all"));
  for (const [tone, name] of filterNames) {
    if (rows.some((row) => row.tone === tone)) filter.add(new Option(name, tone));
  }
  filter.disabled = filter.options.length < 2;
  byId("run-id").textContent = "Run ID " + trace.run_id;
  byId("trace-events").textContent = `${trace.events.length} trace events`;
  byId("audit").hidden = false;
  setNotice("");
  renderRows();
}

function renderRows() {
  const visible = filter.value === "all" ? rows : rows.filter((row) => row.tone === filter.value);
  const showCount = visible.length === rows.length ? rows.length : `${visible.length} of ${rows.length}`;
  const noun = rows.length === 1 ? "source" : "sources";
  byId("source-count").textContent = `${showCount} ${noun} in this run`;
  byId("empty-sources").hidden = visible.length > 0;
  sourceRows.replaceChildren();
  if (!visible.some((row) => row.id === selectedSource)) {
    selectedSource = (visible.find((row) => row.tone === "changed") ?? visible[0])?.id;
  }
  for (const source of visible) {
    const row = byId("source-row").content.firstElementChild.cloneNode(true);
    const button = row.querySelector("button");
    const badge = row.querySelector(".badge");
    button.textContent = source.name;
    badge.textContent = source.label;
    badge.dataset.tone = source.tone;
    const opening = source.event?.new_active_from ?? source.event?.active_from;
    row.querySelector(".opening span").textContent = dateParts(opening).join(" ");
    row.dataset.sourceId = source.id;
    row.addEventListener("click", () => {
      selectedSource = source.id;
      renderSelection();
      if (matchMedia("(max-width: 860px)").matches) inspector.focus();
    });
    sourceRows.append(row);
  }
  renderSelection();
}

function detailItem(label, value) {
  const item = document.createElement("div");
  item.className = "detail-item";
  item.append(textElement("dt", label), textElement("dd", value));
  return item;
}

function changeItem(label, value, className) {
  const item = document.createElement("div");
  const date = textElement("dd", "", className);
  date.append(...dateParts(value).map((part) => textElement("span", part)));
  item.append(textElement("dt", label), date);
  return item;
}

function renderSelection() {
  for (const row of sourceRows.rows) {
    const selected = row.dataset.sourceId === selectedSource;
    row.classList.toggle("selected", selected);
    row.querySelector("button").setAttribute("aria-pressed", String(selected));
  }
  const source = rows.find((row) => row.id === selectedSource);
  const target = byId("inspector-content");
  target.replaceChildren();
  byId("inspector-title").textContent = source?.tone === "changed" ? "Review candidate" : "Source details";
  if (!source) {
    target.append(textElement("p", "No source selected.", "empty"));
    return;
  }
  const event = source.event;
  const isCandidate = source.outcome === "review_candidate_committed";
  const description = isCandidate
    ? (event.prior_active_from === event.new_active_from ? "Generation changed" : "Opening time changed")
    : source.label;
  target.append(textElement("h3", source.name), textElement("p", description));

  const facts = document.createElement("dl");
  if (isCandidate) {
    const change = document.createElement("dl");
    change.className = "change";
    change.append(changeItem("Previous", event.prior_active_from), changeItem("Proposed", event.new_active_from, "proposed"));
    target.append(change);
    facts.append(detailItem("Generation change", `${event.prior_generation} → ${event.new_generation}`));
  } else if (event) {
    for (const [key, label] of [["generation", "Generation"], ["attempts", "Attempts"], ["error", "Reason"],
      ["verdict", "Verdict"], ["detail", "Detail"]]) {
      if (["string", "number"].includes(typeof event[key])) facts.append(detailItem(label, event[key]));
    }
    if (typeof event.active_from === "string") facts.prepend(detailItem("Opening time", dateParts(event.active_from).join(" ")));
    if (facts.children.length) facts.style.marginTop = "18px";
  }
  if (facts.children.length) target.append(facts);

  if (event) {
    const disclosure = document.createElement("details");
    disclosure.append(textElement("summary", "Event JSON"), textElement("pre", JSON.stringify(event, null, 2)));
    target.append(disclosure);
  }
}

filter.addEventListener("change", renderRows);

const savedTheme = (() => {
  try { return localStorage.getItem("agentware-theme"); } catch { return null; }
})();
theme.value = savedTheme === "latte" ? "latte" : "tokyo";
document.documentElement.dataset.theme = theme.value;
theme.addEventListener("change", () => {
  document.documentElement.dataset.theme = theme.value;
  try { localStorage.setItem("agentware-theme", theme.value); } catch { /* storage is optional */ }
});

const traceFile = byId("trace-file");
byId("open-trace").addEventListener("click", () => traceFile.click());
traceFile.addEventListener("change", async () => {
  const file = traceFile.files[0];
  if (!file) return;
  try {
    const trace = validateTrace(JSON.parse(await file.text()));
    runs.set("opened", trace);
    renderRunButtons();
    showRun("opened");
  } catch (error) {
    setNotice(error instanceof SyntaxError ? "That file could not be parsed as JSON." : error.message);
  } finally {
    traceFile.value = "";
  }
});

async function loadDemo() {
  try {
    const response = await fetch("/demo.json");
    if (!response.ok) throw new Error("Demo unavailable");
    const demo = await response.json();
    for (const key of ["baseline", "control", "mixed"]) runs.set(key, validateTrace(demo[key]));
    renderRunButtons();
    showRun(activeRun ?? "mixed");
  } catch {
    if (!activeRun) setNotice("The demo runs could not be loaded. You can still open a local JSON trace.");
  }
}

loadDemo();
