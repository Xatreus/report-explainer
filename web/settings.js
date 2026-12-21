import { $, esc, icon, options } from "./ui.js";
import { api, modal, refresh, notify } from "./main.js";

export let config = [];
export const reader = {
  audience: "General reader",
  language: "English",
  depth: "Balanced",
};
const dialog = $("#dialog");
dialog.addEventListener("close", () => $("#body").replaceChildren());
export function showSettings(providers, callback) {
  const controls = (name, title, list) =>
    `<label>${title}<select name="${name}">${options(
      list.map((k) => [k, k]),
      reader[name],
    )}</select></label>`;
  const provider = (p) => {
    const existing = config.find((c) => c.id === p.id);
    return `<div class="provider" data-provider="${p.id}">
      <label><input type="checkbox" name="enabled" ${existing ? "checked" : ""}> ${esc(p.name)} <small>${p.configured ? "Key in environment" : "Session only"}</small></label>
      <div class="providerFields">
        ${p.id === "openai" ? "<p>Set OPENAI_API_KEY and the optional base URL in .env first.</p>" : `<input aria-label="${esc(p.name)} API key" type="password" name="key" autocomplete="off" placeholder="${p.configured ? "Use environment key" : "Paste API key"}" maxlength="1024">`}
        ${p.id === "cloudflare" ? `<input aria-label="Cloudflare account ID" name="account" autocomplete="off" maxlength="32" placeholder="${p.account ? "Use environment account" : "32-character account ID"}">` : ""}
        <label>Model<input name="model" maxlength="150" value="${esc(existing?.model || p.model)}" placeholder="Model ID"></label>
        <button class="secondary" type="button" data-up>Move up ↑</button>
      </div></div>`;
  };
  const ordered = [
    ...config.map((c) => providers.find((p) => p.id === c.id)),
    ...providers.filter((p) => !config.some((c) => c.id === p.id)),
  ];
  modal(
    "Model settings",
    `<form id="settings"><p>Local by default. For AI actions only, each checked service may receive your question, recent chat history and report excerpts, in order, until an answer passes checks. OpenRouter may route to other services.</p>
    <p class="muted">Free quotas vary. Custom models or paid accounts may incur charges. Keys entered here clear on reload. Do not submit confidential reports to external services.</p>
    <div class="choices">${ordered.map(provider).join("")}</div>
    <h3>AI explanations</h3>
    <div class="prefs">${controls("language", "Language", ["English", "Hindi", "Arabic", "Urdu"])}${controls("depth", "Depth", ["Quick", "Balanced", "Detailed"])}${controls("audience", "Audience", ["General reader", "Student", "Business leader", "Technical reader", "Researcher"])}</div>
    <p id="error" role="alert"></p>
    <div class="row spread"><button class="secondary" type="button" id="local">Use local only</button><button class="primary">Apply settings</button></div>
    </form>`,
  );
  const list = () => [...document.querySelectorAll(".provider")];
  for (const row of list()) {
    const entry = config.find((c) => c.id === row.dataset.provider);
    for (const k of ["key", "account"])
      if (entry?.[k]) row.querySelector("[name=" + k + "]").value = entry[k];
    row.querySelector("[data-up]").onclick = () => {
      if (row.previousElementSibling)
        row.parentNode.insertBefore(row, row.previousElementSibling);
    };
  }
  function finish(next) {
    config = next;
    dialog.close();
    callback();
    notify(
      next.length
        ? "AI enabled for explicit requests."
        : "Only local tools enabled.",
    );
  }
  $("#local").onclick = () => finish([]);
  $("#settings").onsubmit = (e) => {
    e.preventDefault();
    const next = [];
    for (const row of list()) {
      if (!row.querySelector("[name=enabled]").checked) continue;
      const id = row.dataset.provider;
      const p = providers.find((p) => p.id === id);
      const field = (name) =>
        row.querySelector("[name=" + name + "]")?.value.trim() || "";
      const key = field("key"),
        model = field("model"),
        account = field("account");
      if (
        !model ||
        !(/^[!-~]{8,1024}$/.test(key) || (!key && p.configured)) ||
        (id === "cloudflare" &&
          !(/^[a-f0-9]{32}$/i.test(account) || (!account && p.account)))
      ) {
        $("#error").textContent =
          "Check the key, model and required account details for " +
          p.name +
          ".";
        return;
      }
      next.push({ id, key, model, account });
    }
    for (const key of Object.keys(reader))
      reader[key] = e.target.elements[key].value;
    finish(next);
  };
}

export function addReports() {
  modal(
    "Add a report",
    `<form id="import">
  <div class="chips"><button type="button" id="filesTab" aria-pressed="true">Upload files</button><button type="button" id="pasteTab" aria-pressed="false">Paste text</button></div>
  <div id="files"><label class="drop">${icon("upload")}Drop files here or browse
    <small>PDF or UTF-8 TXT · 12 MB each · up to 100 files</small><input type="file" id="upload" multiple accept=".pdf,.txt"></label><p id="filenames"></p></div>
  <div id="paste" hidden><label>Report title<input id="title" maxlength="140" placeholder="Untitled"></label><label>Report text<textarea rows="8" id="text" maxlength="2000000" placeholder="Paste a report or section…"></textarea></label></div>
  <label><input type="checkbox" id="save"> Save to my local library</label>
  <p class="muted">Unchecked reports stay in server memory until removed or the app stops. Saved reports stay in SQLite. Only use this app on your own computer.</p>
  <p id="status" role="status"></p><button type="submit" class="primary">Read report ${icon("arrow")}</button></form>`,
  );
  let files = [];
  const select = (chosen) => {
    files = Array.from(chosen);
    $("#filenames").textContent =
      files.length > 4
        ? files.length + " files selected"
        : files.map((f) => f.name).join(", ");
  };
  $("#upload").onchange = (e) => select(e.target.files);
  const drop = $(".drop");
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("drag");
  };
  drop.ondragleave = () => drop.classList.remove("drag");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("drag");
    select(e.dataTransfer.files);
  };
  function tab(paste) {
    $("#filesTab").setAttribute("aria-pressed", !paste);
    $("#pasteTab").setAttribute("aria-pressed", paste);
    $("#paste").hidden = !paste;
    $("#files").hidden = paste;
  }
  $("#filesTab").onclick = () => tab(false);
  $("#pasteTab").onclick = () => tab(true);
  $("#import").onsubmit = async (e) => {
    e.preventDefault();
    const status = $("#status"),
      submit = e.target.querySelector("[type=submit]"),
      save = $("#save").checked;
    const inputs = $("#paste").hidden
      ? files
      : [
          new File(
            [$("#text").value],
            ($("#title").value.trim() || "Untitled") + ".txt",
          ),
        ];
    if (!inputs.length || inputs.length > 100) {
      status.textContent = "Select between 1 and 100 files.";
      return;
    }
    submit.disabled = true;
    let id,
      notes = [];
    for (const [i, file] of inputs.entries()) {
      if (!status.isConnected) break;
      status.textContent = "Reading " + (i + 1) + " of " + inputs.length + "…";
      try {
        if (file.size > 12 * 1024 * 1024) throw Error("File exceeds 12 MB.");
        const r = await api("import?save=" + save, {
          method: "POST",
          body: file,
          headers: { "X-Report-Name": encodeURIComponent(file.name) },
        });
        id ??= r.id;
        if (r.duplicate) notes.push("Already in library · " + r.file_name);
        if (r.unreadable_pages.length)
          notes.push(
            file.name + " · No text on pages " + r.unreadable_pages.join(", "),
          );
      } catch (err) {
        notes.push(file.name + " · " + err.message);
      }
    }
    if (id) await refresh(id);
    if (!status.isConnected) return;
    if (!id) {
      status.textContent = notes.join("\n");
      submit.disabled = false;
      return;
    }
    if (notes.length)
      modal(
        "Import details",
        `<p class="verbatim">${esc(notes.join("\n"))}</p><button data-do="close" class="primary">View report</button>`,
      );
    else dialog.close();
  };
}
export function help() {
  modal(
    "How it works",
    `<ol>
  <li>Choose an example or add a report. Leave saving unchecked for temporary reading.</li>
  <li>Open any figure or source tag to check its original passage. Local summaries quote selected sentences. Labels and figures are estimates.</li>
  <li>Search using words from the report. Expand search options to include other files.</li>
  <li>Compare two reports. “pp” means percentage points. Check periods and units yourself.</li>
  <li>Use Model settings to opt into external explanations and ordered backups. Check all answers against their sources.</li>
  <li>Export the current view as a text file.</li></ol>`,
  );
}
