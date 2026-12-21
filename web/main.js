import {
  $,
  esc,
  icon,
  nav,
  views,
  fmtName,
  figure,
  num,
  options,
  art,
  pageRef,
} from "./ui.js";
import { showSettings, config, reader, addReports, help } from "./settings.js";

const view = $("#view"),
  dialog = $("#dialog");
const state = {
  docs: [],
  active: null,
  report: null,
  page: "overview",
  left: "",
  right: "",
  answer: null,
  chat: null,
  summary: null,
  insights: null,
};
let version = 0,
  noticeTimer,
  filter = "",
  expanded = false;
const sources = new Map();
const current = () => state.docs.find((d) => d.id === state.active);
const label = (id) => fmtName(state.docs.find((d) => d.id === id));
const reportOptions = (id) =>
  options(
    state.docs.map((d) => [d.id, fmtName(d) + " · " + d.kind]),
    id,
  );
const icons = () =>
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.prepend(
      document.createRange().createContextualFragment(icon(el.dataset.icon)),
    );
    el.removeAttribute("data-icon");
  });
icons();
$("#nav").innerHTML = $("#mobileNav").innerHTML = nav;

export function notify(text) {
  clearTimeout(noticeTimer);
  $("#notice").textContent = text;
  noticeTimer = setTimeout(() => ($("#notice").textContent = ""), 5000);
}
export async function api(url, init = {}) {
  const res = await fetch("/api/" + url, {
    ...init,
    headers: { "X-Report-Client": "1", ...init.headers },
  });
  if (!res.ok)
    throw new Error(
      (await res.json().catch(() => ({}))).detail ||
        "Request failed. Try again.",
    );
  return res.json();
}
export function modal(title, html) {
  $("#dialogTitle").textContent = title;
  $("#body").innerHTML = html;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
export function mode() {
  $("#mode").innerHTML = config.length
    ? icon("star") +
      esc(state.providers.find((p) => p.id === config[0].id).name) +
      (config.length > 1 ? ` +${config.length - 1}` : "")
    : icon("lock") + "Local mode";
  $("#mode").title = config.length
    ? "Review enabled providers"
    : "No external AI enabled";
}
function sidebar() {
  const docs = state.docs.filter((d) =>
    fmtName(d).toLowerCase().includes(filter.toLowerCase()),
  );
  $("#docs").innerHTML =
    ["temporary", "saved", "sample"]
      .map((kind) => {
        const subset = docs.filter((d) => d.kind === kind);
        return subset.length
          ? `<small>${{ saved: "Saved", temporary: "Temporary", sample: "Examples" }[kind]}</small>` +
              subset
                .map(
                  (d) =>
                    `<div class="doc ${state.active === d.id ? "on" : ""}"><button data-id="${d.id}" title="${esc(d.file_name)}">${icon("file")}<span>${esc(fmtName(d))}</span></button>${kind === "sample" ? "" : `<button data-remove="${d.id}" class="icon" aria-label="Remove ${esc(d.file_name)}">${icon("trash")}</button>`}</div>`,
                )
                .join("")
          : "";
      })
      .join("") || "<p>No matching reports.</p>";
}
export async function refresh(id) {
  Object.assign(state, await api("library"));
  mode();
  filter = $("#filter").value = "";
  await openReport(
    id && state.docs.some((d) => d.id === id) ? id : state.docs[0].id,
  );
}
async function openReport(id) {
  const ticket = ++version;
  state.active = id;
  state.chat = null;
  state.answer = state.summary = state.report = state.insights = null;
  state.right = id;
  const other =
    state.docs.find((d) => d.id !== id && d.kind === current().kind) ||
    state.docs.find((d) => d.id !== id);
  state.left = other?.id;
  if (
    current().kind === "sample" &&
    current().file_name.includes("q1") &&
    other?.kind === "sample"
  )
    [state.left, state.right] = [id, other.id];
  expanded = false;
  sources.clear();
  sidebar();
  view.innerHTML = '<p class="loading">Reading report…</p>';
  const report = await api("reports/" + id);
  if (ticket !== version) return;
  state.report = report;
  report.sources.forEach((s) => sources.set(s.id, s));
  await page("overview");
}
function citation(id) {
  const s = sources.get(id);
  return `<button class="cite" data-source="${esc(id)}" title="Inspect ${esc(s?.file_name)}" aria-label="Inspect source ${esc(s?.file_name)} ${esc(s && pageRef(s))}">${s?.document_id !== state.active ? esc(s?.file_name) + " · " : ""}${esc(s ? pageRef(s) : id)}</button>`;
}
function passage(s) {
  return `<article class="passage"><div class="label">${icon("file")}${esc(s.file_name)} · ${pageRef(s)}</div><p dir="auto">${esc(s.text)}</p></article>`;
}
const glossary = new Map([
  [
    "revenue",
    "Money earned from sales before subtracting costs. Revenue alone cannot tell you whether the business made a profit.",
  ],
  [
    "operating expenses",
    "The cost of running the business, such as wages and rent. Check which costs the report includes.",
  ],
  [
    "online conversion rate",
    "The share of online visits or visitors that lead to a desired action, such as an order. Check which group is counted.",
  ],
  [
    "average delivery time",
    "The typical wait measured as a mean. A few late orders can pull the average up.",
  ],
  [
    "customer returns",
    "The share of orders or items sent back by customers. Check whether exchanges count.",
  ],
  [
    "gross margin",
    "The share of sales left after paying the direct costs of the goods or services sold.",
  ],
  [
    "net income",
    "What remains after subtracting expenses and taxes from income for the period.",
  ],
  [
    "churn rate",
    "The share of customers who leave during a period. Check which customers were counted at the start.",
  ],
]);
function inspect(id, metric) {
  const s = sources.get(id);
  const meaning = glossary.get(metric?.toLowerCase());
  if (s)
    modal(
      metric || "Source passage",
      (meaning ? "<h3>In plain language</h3><p>" + esc(meaning) + "</p>" : "") +
        passage(s) +
        `<button class="secondary" data-do="close">Back to reading</button>`,
    );
}
function lines(items) {
  return items
    .map(
      (item) =>
        `<li><span dir="auto">${esc(item.text || item.name)}</span> ${citation(item.source_id)}</li>`,
    )
    .join("");
}
const heading = (title, detail) =>
  `<div class="heading"><h1>${title}</h1><p>${esc(detail)}</p></div>`;
function overview() {
  const d = current(),
    b = state.report.brief,
    sample = d.kind === "sample";
  const title = sample
    ? "Northstar Retail"
    : d.file_name.replace(/\.(txt|pdf)$/i, "") || d.file_name;
  const sections = [
    ["findings", "Key findings", "book"],
    ["risks", "Risks to watch", "flag"],
    ["actions", "Next steps", "check"],
    ["limitations", "Limitations", "help"],
    ["entities", "Names to check", "file"],
  ].filter(([key]) => b[key].length);
  view.innerHTML = `<section class="hero">${art()}<div class="heroText">
    <div class="label"><span class="beacon"></span> ${sample ? "Sample report" : d.kind === "temporary" ? "Temporary report" : "Saved locally"}</div>
    <h1>${esc(title)}</h1>
    <p>${sample ? "Quarterly operating review &nbsp;·&nbsp; " + (d.file_name.includes("q2") ? "Q2" : "Q1") + " 2026" : esc(d.file_name.split(".").pop().toUpperCase()) + " &nbsp;·&nbsp; " + num(d.characters) + " characters"} &nbsp;·&nbsp; <span class="chunkCount">${num(d.chunks)} passage${d.chunks === 1 ? "" : "s"}</span></p>
    <div class="row"><button class="primary" data-page="ask">${icon("ask")}Ask this report</button><button class="glass" data-page="compare">${icon("compare")}Compare</button></div>
  </div></section>
  ${
    b.metrics.length
      ? `<div class="sectionTitle"><h2>At a glance</h2><span>${b.metrics.length > 4 ? `<button data-do="expand">${expanded ? "Show less" : "All " + b.metrics.length + " figures"}</button>` : "Select a figure to see its source"}</span></div>
    <div class="metrics">${b.metrics
      .slice(0, expanded ? 120 : 4)
      .map(
        (m) =>
          `<button class="metric" data-metric="${esc(m.name)}" data-source="${m.source_id}" title="${esc(m.name + " · " + m.unit + " " + m.period)}"><span>${esc(m.name)}${icon("link")}</span><strong>${figure(m.value, m.unit)}</strong></button>`,
      )
      .join("")}</div>`
      : ""
  }
  <div class="columns"><section class="panel brief">
  <div class="sectionTitle"><h2>Report brief</h2><button class="secondary" data-do="explain">${icon("star")}Explain with AI</button></div>
  <p class="muted">Local excerpts · Select a source tag to check the wording.</p>
  <div id="aiResult">${result(state.summary)}</div>
  ${sections.map(([key, title, i]) => `<details id="${key}" ${["findings", "risks"].includes(key) ? "open" : ""}><summary>${icon(i)}${title}<small>${b[key].length}</small>${icon("right")}</summary><ul>${lines(b[key])}</ul></details>`).join("")}
  </section><div class="side"><section class="panel"><h3>Explore the report</h3><p class="muted">Jump to a section</p>
    ${sections.map(([key, title, i]) => `<button data-jump="${key}">${icon(i)}${title}${icon("right")}</button>`).join("")}
    <button data-page="sources">${icon("layers")}All passages${icon("right")}</button>
  </section><button class="outline" data-do="add">${icon("plus")}Add your own report</button></div></div>`;
  const hero = $(".hero");
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    hero.onpointermove = (e) => {
      const rect = hero.getBoundingClientRect();
      $("#paperstack").setAttribute(
        "transform",
        `translate(${((e.clientX - rect.left) / rect.width) * 22 - 11} ${((e.clientY - rect.top) / rect.height) * 12 - 6})`,
      );
    };
    hero.onpointerleave = () => $("#paperstack")?.removeAttribute("transform");
  }
}
function result(r) {
  if (!r) return "";
  const title = r.generated
    ? "AI explanation · " + esc(r.attempts.at(-1).name)
    : r.items.length
      ? "Matching excerpts"
      : "No matching passages";
  return `<section class="result"><h3>${title}</h3>
  ${r.requested && !r.generated && r.items.length ? '<p class="alert">AI unavailable or answer could not be verified. Showing local excerpts.</p>' : ""}
  ${r.attempts.length ? `<p class="muted">${r.attempts.map((a) => esc(a.name + " · " + a.status)).join(" → ")}</p>` : ""}
  ${r.generated ? `<p class="muted">${r.sampled ? "Based on selected excerpts. " : ""}Check the original passages before relying on these claims.</p>` : ""}
  ${r.items.length ? `<ul>${lines(r.items)}</ul>` : "<p>Try a specific word or phrase from the report.</p>"}
  ${r.trace.length ? `<details><summary>Analyst searches</summary>${r.trace.map((t) => `<p>${esc(t.query)} ${t.sources.map(citation).join(" ")}</p>`).join("")}</details>` : ""}
  ${r.question && r.sources.length ? `<details><summary>Retrieved passages (${r.sources.length})</summary>${r.sources.map(passage).join("")}</details>` : ""}</section>`;
}
async function run(button, payload, target) {
  const ticket = ++version;
  const providers = config.map((p) => ({ ...p }));
  const area = $(target);
  if (payload.question) state.answer = null;
  else state.summary = null;
  area.innerHTML = `<p class="loading">${providers.length ? "Checking evidence with selected providers" : "Searching local passages"}…</p>`;
  button.disabled = true;
  try {
    const scope = JSON.stringify([!!providers.length, [...payload.ids].sort()]);
    const memory = payload.question ? {
      remember: true,
      conversation_id: state.chat?.scope === scope ? state.chat.id : null,
    } : {};
    const response = await api("read", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...reader, ...payload, providers, ...memory }),
    });
    if (ticket !== version) return;
    response.sources.forEach((s) => sources.set(s.id, s));
    const answer = { ...response, requested: providers.length > 0, ...payload };
    if (payload.question) {
      state.chat = response.conversation_id ? {scope, id: response.conversation_id} : null;
      state.answer = answer;
    }
    else state.summary = answer;
    area.innerHTML = result(answer);
  } catch (e) {
    area.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}
function ask() {
  const a = state.answer;
  view.innerHTML =
    heading("Ask reports", fmtName(current())) +
    `<section class="panel">
  <div class="row spread"><small>Follow-ups use up to four recent answers for the same reports and mode.</small><button type="button" id="newChat">New chat</button></div>
  <form id="questionForm"><label for="question">What would you like to know?</label>
  <textarea id="question" maxlength="1000" rows="3" placeholder="Which risks could affect delivery?" required>${esc(a?.question)}</textarea>
  <div class="chips">${["What are the main risks?", "What changed in revenue?", "What are the next steps?"].map((q) => `<button type="button" data-question="${q}">${q}</button>`).join("")}</div>
  <details><summary>Search scope and options ${icon("right")}</summary>
  <fieldset><legend>Reports to search · up to 20</legend>${state.docs.map((d) => `<label><input type="checkbox" name="docs" value="${d.id}" ${(a?.ids || [state.active]).includes(d.id) ? "checked" : ""}>${esc(fmtName(d))}</label>`).join("")}</fieldset>
  <label>Passages to retrieve <input type="number" min="1" max="12" id="count" value="${a?.limit || 5}"></label>
  ${state.semantic ? '<label><input type="checkbox" id="rerank"> Rerank locally (downloads an extra model)</label>' : ""}
  </details>
  <div class="row spread"><label><input type="checkbox" id="analyst" ${!config.length ? "disabled" : ""}> Analyst review ${!config.length ? "(requires AI)" : ""}</label>
  <button class="primary" type="submit">${config.length ? "Ask with AI" : "Find excerpts"}${icon("arrow")}</button></div>
  <p class="muted">${config.length ? "Selected providers receive the question, recent chat history and matching passages. Analyst review can run additional searches and checks the draft." : "Local search uses words from your question. You can enable AI answers in Model settings."}</p>
  </form></section><div id="answer">${result(a)}</div>`;
  $("#newChat").onclick = () => {
    version++;
    if (state.chat) api("forget", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ conversation_id: state.chat.id }),
    }).catch((e) => notify(e.message));
    state.chat = state.answer = null;
    $("#question").value = "";
    $("#answer").replaceChildren();
    $("#question").focus();
  };
  const form = $("#questionForm");
  form.oninput = () => {
    state.answer = null;
    $("#answer").innerHTML = "";
    version++;
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    const ids = new FormData(form).getAll("docs"),
      question = $("#question").value.trim();
    if (!ids.length || ids.length > 20 || !question)
      return notify("Enter a question and choose 1–20 reports.");
    run(
      form.querySelector("[type=submit]"),
      {
        question,
        ids,
        limit: Number($("#count").value) || 5,
        analyst: $("#analyst").checked,
        rerank: !!$("#rerank")?.checked,
      },
      "#answer",
    );
  };
}
function browse() {
  view.innerHTML =
    heading("Source passages", fmtName(current())) +
    `<input type="search" id="find" aria-label="Search within passages" placeholder="Search within this report"><div id="matches"></div><div id="passages"></div><button class="secondary" id="more">Show more</button>`;
  let limit = 20;
  function show() {
    const term = $("#find").value.trim().toLowerCase();
    const rows = state.report.sources.filter((s) =>
      s.text.toLowerCase().includes(term),
    );
    $("#matches").textContent = rows.length + " matching passages";
    $("#passages").innerHTML = rows.slice(0, limit).map(passage).join("");
    $("#more").hidden = limit >= rows.length;
  }
  $("#find").oninput = () => {
    limit = 20;
    show();
  };
  $("#more").onclick = () => {
    limit += 20;
    show();
  };
  show();
}
async function insights() {
  const initial = [
    current(),
    ...state.docs.filter(
      (d) =>
        d.id !== state.active &&
        (d.kind === "sample") === (current().kind === "sample"),
    ),
  ].slice(0, 10);
  view.innerHTML =
    heading(
      "Library insights",
      "Browse figures, possible names and risk excerpts across reports. All extraction here runs locally.",
    ) +
    `
    <section class="panel">
    <details><summary>Choose reports ${icon("right")}</summary><form id="scope">
    <fieldset><legend>Include up to 20 reports</legend>${state.docs.map((d) => `<label><input type="checkbox" name="ids" value="${d.id}" ${initial.includes(d) ? "checked" : ""}>${esc(fmtName(d))} · ${d.kind}</label>`).join("")}</fieldset>
    <button class="primary">Update insights</button></form></details>
    <div id="analysis"></div></section>`;
  async function load(ids) {
    if (!ids.length || ids.length > 20)
      return notify("Select between 1 and 20 reports.");
    const ticket = ++version;
    const area = $("#analysis");
    area.innerHTML = '<p class="loading">Reading selected reports…</p>';
    state.insights = null;
    const groups = await api("insights", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
    if (ticket !== version) return;
    state.insights = groups;
    groups.forEach((g) => g.sources.forEach((s) => sources.set(s.id, s)));
    const metrics = groups.flatMap((g) =>
      g.metrics.map((m) => ({ ...m, id: g.id })),
    );
    const key = (m) => m.name.toLowerCase() + " · " + m.unit;
    const keys = [
      ...new Map(
        metrics.map((m) => [key(m), m.name + (m.unit ? " · " + m.unit : "")]),
      ),
    ];
    area.innerHTML = `<h2>${groups.length} report${groups.length === 1 ? "" : "s"} · ${metrics.length} figures</h2>
      ${keys.length ? `<label>Explore one metric<select id="metricSelect">${options(keys, keys[0][0])}</select></label><div id="bars"></div><p class="muted">Only matching names and units are grouped. Bars show size, including negative values by magnitude.</p>` : "<p>No labeled figures found. Try another report or inspect Sources.</p>"}
      <label>Filter excerpts<input type="search" id="riskFilter" placeholder="Find a risk or name"></label><div id="topics"></div>`;
    function chart() {
      const selected = metrics.filter(
        (m) => key(m) === $("#metricSelect").value,
      );
      const max = Math.max(...selected.map((m) => Math.abs(m.value))) || 1;
      $("#bars").innerHTML = selected
        .map(
          (
            m,
          ) => `<div class="comparison"><div class="sectionTitle"><span>${esc(label(m.id))} ${esc(m.period)}</span><strong>${figure(m.value, m.unit)} ${citation(m.source_id)}</strong></div>
        <svg viewBox="0 0 200 10" preserveAspectRatio="none" aria-hidden="true"><rect width="${(200 * Math.abs(m.value)) / max}" height="10" rx="4"/></svg></div>`,
        )
        .join("");
    }
    function topics() {
      const term = $("#riskFilter").value.trim().toLowerCase();
      $("#topics").innerHTML =
        groups
          .map((g) => {
            const items = [...g.risks, ...g.entities].filter((m) =>
              (m.text || m.name).toLowerCase().includes(term),
            );
            return items.length
              ? `<details open><summary>${esc(label(g.id))} <small>${items.length}</small>${icon("right")}</summary><ul>${lines(items)}</ul></details>`
              : "";
          })
          .join("") || "<p>No matching names or risks found.</p>";
    }
    if (keys.length) {
      $("#metricSelect").onchange = chart;
      chart();
    }
    $("#riskFilter").oninput = topics;
    topics();
  }
  $("#scope").onsubmit = (e) => {
    e.preventDefault();
    load(new FormData(e.target).getAll("ids")).catch(showError);
  };
  await load(initial.map((d) => d.id));
}
async function compare() {
  const ticket = ++version;
  const { left, right } = state;
  state.diff = null;
  view.innerHTML =
    heading(
      "Compare reports",
      "Choose the baseline on the left. Review the original units and periods before drawing conclusions.",
    ) +
    `
  <section class="panel pair"><label>Earlier report<select id="left">${reportOptions(left)}</select></label><button class="icon" data-do="swap" aria-label="Swap reports">${icon("compare")}</button><label>Later report<select id="right">${reportOptions(right)}</select></label></section>
  <div id="difference" class="panel"><p class="loading">Comparing reports…</p></div>`;
  for (const key of ["left", "right"])
    $("#" + key).onchange = (e) => {
      state[key] = e.target.value;
      compare().catch(showError);
    };
  const area = $("#difference");
  if (left === right) {
    area.textContent = "Choose two different reports.";
    return;
  }
  const [diff, before, after] = await Promise.all([
    api("compare/" + left + "/" + right),
    ...[left, right].map((id) =>
      id === state.active ? state.report : api("reports/" + id),
    ),
  ]);
  if (ticket !== version) return;
  [...before.sources, ...after.sources].forEach((s) => sources.set(s.id, s));
  state.diff = diff;
  function bar(v, maximum) {
    return `<svg viewBox="0 0 180 8" preserveAspectRatio="none" aria-hidden="true"><rect width="${(180 * Math.abs(v)) / maximum}" height="8" rx="4"/></svg>`;
  }
  area.innerHTML =
    `<h2>Shared figures</h2><p class="muted">Only unique metric names with matching units show a change. Bar lengths show magnitude.</p>` +
    (diff.shared_metrics
      .map((m) => {
        const max =
          Math.max(
            Math.abs(m.earlier_normalized),
            Math.abs(m.later_normalized),
          ) || 1;
        const change =
          m.normalized_unit === "percent"
            ? num(m.absolute_change) + " pp"
            : m.percentage_change != null
              ? num(+m.percentage_change.toFixed(2)) + "%"
              : "No % from zero";
        return `<div class="comparison"><div class="sectionTitle"><h3>${esc(m.name)}</h3><strong>${m.comparable ? (m.absolute_change > 0 ? "+" : "") + change : "Units differ"}</strong></div>
      <div class="pair">${["earlier", "later"].map((key) => `<div>${figure(m[key + "_value"], m[key + "_unit"])} ${citation(m[key + "_source"])}${m.comparable ? bar(m[key + "_normalized"], max) : ""}</div>`).join("")}</div></div>`;
      })
      .join("") ||
      "<p>No unambiguous shared figures found. Review the excerpts below.</p>") +
    `
  <h2>Risk review</h2><p class="muted">Similar wording can describe different risks. An omission does not establish resolution.</p>
  ${diff.risk_review.matches.map((m) => `<p>${esc(m.earlier_risk)} → ${esc(m.later_risk)} · ${Math.round(m.similarity * 100)}% similarity</p>`).join("")}
  <div class="pair">${[before, after].map((r, i) => `<div><h3>${esc(label(i ? right : left))}</h3><ul>${lines(r.brief.risks.length ? r.brief.risks : r.brief.findings)}</ul></div>`).join("")}</div>`;
}
async function page(key) {
  if (!state.report) return;
  ++version;
  state.page = key;
  state.diff = null;
  state.insights = null;
  $("#location").textContent = views[key][1];
  document
    .querySelectorAll("nav button")
    .forEach((b) =>
      b.setAttribute("aria-current", b.dataset.page === key ? "page" : "false"),
    );
  view.setAttribute("aria-busy", "false");
  await { overview, ask, compare, insights, sources: browse }[key]();
  window.scrollTo(0, 0);
  view.focus({ preventScroll: true });
}
function download() {
  if (!state.report) return;
  const lines = [fmtName(current()), ""];
  const write = (item) => {
    const s = sources.get(item.source_id);
    lines.push(
      (item.text || item.name) +
        (item.value != null ? " " + item.value + " " + item.unit : "") +
        " [" +
        s.file_name +
        " · " +
        pageRef(s) +
        "]",
    );
  };
  if (state.page === "ask") {
    if (!state.answer) return notify("Ask a question first.");
    lines.push(
      state.answer.question,
      state.answer.generated ? "AI answer" : "Local excerpts",
    );
    state.answer.items.forEach(write);
  } else if (state.page === "compare") {
    if (!state.diff || state.left === state.right)
      return notify("Choose two reports first.");
    lines.push(label(state.left) + " → " + label(state.right));
    state.diff.shared_metrics.forEach((m) =>
      lines.push(
        m.name +
          " " +
          m.earlier_value +
          " " +
          m.earlier_unit +
          " → " +
          m.later_value +
          " " +
          m.later_unit,
      ),
    );
    lines.push(
      "New risk labels",
      ...state.diff.new_risks,
      "Missing risk labels (check manually)",
      ...state.diff.risks_no_longer_listed,
    );
  } else if (state.page === "insights") {
    if (!state.insights) return notify("Load reports first.");
    for (const group of state.insights) {
      lines.push("", label(group.id));
      for (const kind of ["metrics", "risks", "entities"])
        group[kind].forEach(write);
    }
  } else if (state.page === "sources") {
    state.report.sources.forEach((s) => lines.push(pageRef(s), s.text, ""));
  } else {
    if (state.summary?.generated) {
      lines.push("AI explanation");
      state.summary.items.forEach(write);
    }
    for (const [key, items] of Object.entries(state.report.brief)) {
      if (items.length) {
        lines.push("", key.toUpperCase());
        items.forEach(write);
      }
    }
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }),
  );
  link.download = "report-" + state.page + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}
function menu(open) {
  $("#rail").classList.toggle("visible", open);
  $("#shade").hidden = !open;
}
function showError(e) {
  notify(e.message);
  if (!state.report)
    view.textContent = "Could not load the library. Refresh to try again.";
}
$("#filter").oninput = (e) => {
  filter = e.target.value;
  sidebar();
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") menu(false);
});
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.do !== "menu") menu(false);
  try {
    if (d.page) await page(d.page);
    if (d.id) await openReport(d.id);
    if (d.source) inspect(d.source, d.metric);
    if (d.jump) {
      const section = $("#" + d.jump);
      section.open = true;
      section.scrollIntoView({ block: "center" });
      section.querySelector("summary").focus({ preventScroll: true });
    }
    if (d.question) {
      $("#question").value = d.question;
      $("#question").dispatchEvent(new Event("input", { bubbles: true }));
      $("#question").focus();
    }
    if (d.remove) {
      modal(
        "Remove report?",
        `<p>Remove ${esc(label(d.remove))} and its indexed passages from this workspace?</p><div class="row"><button class="secondary" data-do="close">Cancel</button><button class="danger" id="confirm">Remove report</button></div>`,
      );
      $("#confirm").onclick = async () => {
        try {
          await api("reports/" + d.remove, { method: "DELETE" });
          dialog.close();
          await refresh(state.active);
        } catch (err) {
          notify(err.message);
        }
      };
    }
    switch (d.do) {
      case "menu":
        menu($("#shade").hidden);
        break;
      case "theme":
        document.documentElement.classList.toggle("night");
        break;
      case "filter":
        $("#filter").hidden = !$("#filter").hidden;
        $("#filter").focus();
        filter = $("#filter").value = "";
        sidebar();
        if (innerWidth < 861) menu(true);
        break;
      case "expand":
        expanded = !expanded;
        overview();
        break;
      case "close":
        dialog.close();
        break;
      case "help":
        help();
        break;
      case "settings":
        showSettings(state.providers, () => {
          mode();
          if (state.page === "ask") {
            version++;
            ask();
          }
        });
        break;
      case "add":
        addReports();
        break;
      case "export":
        download();
        break;
      case "swap":
        [state.left, state.right] = [state.right, state.left];
        await compare();
        break;
      case "explain":
        if (!config.length) showSettings(state.providers, mode);
        else await run(b, { ids: [state.active] }, "#aiResult");
        break;
    }
  } catch (err) {
    showError(err);
  }
});
refresh().catch(showError);
