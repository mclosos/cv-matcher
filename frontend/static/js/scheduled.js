/* ============================================================
   CV Matcher · Scheduled Searches  (multi-task UI)
   ============================================================ */

const API = {
  tasks:        "/scheduler/tasks",
  task:         (id) => `/scheduler/tasks/${id}`,
  results:      (id) => `/scheduler/tasks/${id}/results`,
  runNow:       (id) => `/scheduler/tasks/${id}/run-now`,
  validateUrls: "/scheduler/validate/urls",
  locSearch:    "/scheduler/locations/search",
};

// ─── State ─────────────────────────────────────────────
let state = {
  view:      "list",            // "list" | "wizard"
  editingId: null,              // task id when editing, null for create
  cvFile:    null,
  cvLoaded:  false,             // whether existing task already has a CV
  urls:      [],                // [{url, status: "ok"|"err"|"checking", siteName, error}]
  filter:    [],                // ["DACH", "France", …]
};

const $ = (id) => document.getElementById(id);

// ─── Init ──────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", init);

async function init() {
  // Hour selector
  const sel = $("f-hour");
  for (let h = 0; h < 24; h++) {
    const o = document.createElement("option");
    o.value = h;  o.textContent = String(h).padStart(2, "0");
    if (h === 9) o.selected = true;
    sel.appendChild(o);
  }

  // Drop-zone
  const drop = $("drop-zone");
  drop.addEventListener("click", () => $("f-file").click());
  drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("drag"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
  drop.addEventListener("drop", e => {
    e.preventDefault(); drop.classList.remove("drag");
    if (e.dataTransfer.files[0]) handleCvFile(e.dataTransfer.files[0]);
  });
  $("f-file").addEventListener("change", e => {
    if (e.target.files[0]) handleCvFile(e.target.files[0]);
  });

  // URL add
  $("btn-add-url").addEventListener("click", addUrl);
  $("url-input").addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); addUrl(); }
  });

  // Buttons
  $("btn-new-task").addEventListener("click", () => openWizard(null));
  $("btn-empty-create").addEventListener("click", () => openWizard(null));
  $("btn-wizard-cancel").addEventListener("click", () => switchView("list"));
  $("btn-save").addEventListener("click", saveTask);

  // Location autocomplete
  initLocationPicker();

  // Initial load
  await refreshList();
}


/* ═══════════════════════════════════════════════════════
   LIST VIEW
   ═══════════════════════════════════════════════════════ */
async function refreshList() {
  switchView("list");
  const data = await fetchJson(API.tasks);
  if (!data) return;
  const grid = $("task-grid");
  const empty = $("empty-state");
  const sub  = $("page-sub");

  sub.textContent = `${data.count}/${data.max_tasks} schedules used.`;
  $("btn-new-task").disabled = !data.can_add;

  grid.innerHTML = "";
  if (!data.tasks.length) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  for (const t of data.tasks) {
    grid.appendChild(renderTaskCard(t));
  }
}

function renderTaskCard(t) {
  const el = document.createElement("div");
  el.className = "task-card";

  const filterText = (t.location_filter || []).length
    ? t.location_filter.map(esc).join(", ")
    : "any location";

  el.innerHTML = `
    <div class="task-head">
      <div class="task-name">${esc(t.name || t.id)}</div>
      <span class="task-status status-${esc(t.status)}">${esc(t.status)}</span>
    </div>
    <div class="task-meta">
      <div>⏰ <strong>${esc(t.cron_weekdays)}</strong> at
           ${pad(t.cron_hour)}:${pad(t.cron_minute)} UTC</div>
      <div>🌍 ${filterText}</div>
      <div>🔗 ${t.urls.length} URL${t.urls.length === 1 ? "" : "s"}</div>
      <div>${t.telegram_configured ? "✓ Telegram" : "✕ no Telegram"}</div>
      ${t.next_run ? `<div class="task-next">Next: ${fmtTime(t.next_run)}</div>` : ""}
      ${t.last_run_at ? `<div class="task-last">Last: ${fmtTime(t.last_run_at*1000)}
        — ${(t.last_results || []).length} match(es)</div>` : ""}
    </div>
    <div class="task-actions">
      <button class="btn-mini" data-act="run">Run now</button>
      <button class="btn-mini" data-act="edit">Edit</button>
      <button class="btn-mini btn-mini-danger" data-act="del">Delete</button>
    </div>
  `;

  el.querySelector('[data-act="run"]').addEventListener("click",
    () => runNow(t.id));
  el.querySelector('[data-act="edit"]').addEventListener("click",
    () => openWizard(t.id));
  el.querySelector('[data-act="del"]').addEventListener("click",
    () => deleteTask(t.id, t.name || t.id));

  return el;
}

async function runNow(id) {
  const r = await fetchJson(API.runNow(id), { method: "POST" });
  if (r) alert("Triggered. Check back in a few seconds for results.");
}

async function deleteTask(id, name) {
  if (!confirm(`Delete schedule "${name}"? This cannot be undone.`)) return;
  await fetchJson(API.task(id), { method: "DELETE" });
  await refreshList();
}


/* ═══════════════════════════════════════════════════════
   WIZARD VIEW (create/edit)
   ═══════════════════════════════════════════════════════ */
async function openWizard(taskId) {
  state.editingId = taskId;
  state.cvFile    = null;
  state.cvLoaded  = false;
  state.urls      = [];
  state.filter    = [];

  // Reset form
  $("f-name").value     = "";
  $("f-weekdays").value = "mon-fri";
  $("f-hour").value     = "9";
  $("f-minute").value   = "0";
  $("f-tg-token").value = "";
  $("f-tg-chat").value  = "";
  $("loc-input").value  = "";
  $("url-input").value  = "";
  $("wizard-error").classList.add("hidden");
  $("drop-text").textContent = "Drop PDF or click to browse";
  $("f-cv-status").textContent = "";
  renderUrls();
  renderChips();

  if (taskId) {
    $("wizard-title").textContent = "Edit scheduled search";
    const data = await fetchJson(API.task(taskId));
    if (data && data.task) {
      const t = data.task;
      $("f-name").value     = t.name || "";
      $("f-weekdays").value = t.cron_weekdays || "mon-fri";
      $("f-hour").value     = String(t.cron_hour ?? 9);
      $("f-minute").value   = String(t.cron_minute ?? 0);
      $("f-tg-token").value = "";   // never echo back
      $("f-tg-chat").value  = t.telegram_chat_id || "";
      state.urls = (t.urls || []).map(u =>
        ({ url: u, status: "ok", siteName: "" }));
      state.filter = [...(t.location_filter || [])];
      state.cvLoaded = true;
      $("f-cv-status").textContent =
        "✓ existing resume on file — upload a new one to replace.";
      renderUrls();
      renderChips();
    }
  } else {
    $("wizard-title").textContent = "New scheduled search";
  }

  switchView("wizard");
}

function handleCvFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    $("f-cv-status").textContent = "⚠ PDF only.";
    return;
  }
  state.cvFile = file;
  $("drop-text").textContent = "📄 " + file.name;
  $("f-cv-status").textContent = "Ready to upload.";
}

async function addUrl() {
  const v = $("url-input").value.trim();
  if (!v) return;
  $("url-input").value = "";

  const entry = { url: v, status: "checking" };
  state.urls.push(entry);
  renderUrls();

  // Validate
  const data = await fetchJson(API.validateUrls, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ urls: [v] }),
  });
  const r = data?.results?.[0];
  if (r?.supported) {
    entry.status = "ok"; entry.siteName = r.site?.name || "";
  } else {
    entry.status = "err";
    entry.error  = r?.valid ? "Not supported" : "Invalid URL";
  }
  renderUrls();
}

function removeUrl(i) {
  state.urls.splice(i, 1);
  renderUrls();
}

function renderUrls() {
  const root = $("url-list");
  root.innerHTML = "";
  state.urls.forEach((e, i) => {
    const row = document.createElement("div");
    row.className = "url-entry";
    const badgeCls = e.status === "ok" ? "badge-ok"
                   : e.status === "err" ? "badge-err"
                   : "badge-wait";
    const badgeTxt = e.status === "ok" ? (e.siteName || "ok")
                   : e.status === "err" ? (e.error || "✕")
                   : "checking…";
    row.innerHTML = `
      <span class="url-text" title="${esc(e.url)}">${esc(e.url)}</span>
      <span class="badge ${badgeCls}">${esc(badgeTxt)}</span>
      <button class="btn-x" title="Remove">✕</button>
    `;
    row.querySelector("button").addEventListener("click",
      () => removeUrl(i));
    root.appendChild(row);
  });
}


/* ═══════════════════════════════════════════════════════
   LOCATION PICKER (autocomplete + chips)
   ═══════════════════════════════════════════════════════ */
function initLocationPicker() {
  const input   = $("loc-input");
  const suggest = $("loc-suggest");

  let debounceTimer = null;
  input.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(async () => {
      const q = input.value.trim();
      if (q.length < 1) { suggest.classList.add("hidden"); return; }
      const data = await fetchJson(`${API.locSearch}?q=${encodeURIComponent(q)}&limit=12`);
      renderSuggest(data?.results || []);
    }, 120);
  });
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") {
      e.preventDefault();
      const first = suggest.querySelector(".loc-row");
      if (first) first.click();
    }
    if (e.key === "Escape") suggest.classList.add("hidden");
  });
  document.addEventListener("click", e => {
    if (!suggest.contains(e.target) && e.target !== input) {
      suggest.classList.add("hidden");
    }
  });
}

function renderSuggest(rows) {
  const suggest = $("loc-suggest");
  suggest.innerHTML = "";
  if (!rows.length) {
    suggest.innerHTML = '<div class="loc-empty">No matches</div>';
    suggest.classList.remove("hidden");
    return;
  }
  rows.forEach(r => {
    const el = document.createElement("div");
    el.className = "loc-row";
    const tag = r.type === "region" ? "REGION" : "country";
    el.innerHTML = `
      <span class="loc-type loc-type-${r.type}">${tag}</span>
      <span class="loc-name">${esc(r.name)}</span>
      ${r.type === "region"
        ? `<span class="loc-extra">${r.countries.length} countries</span>`
        : `<span class="loc-extra">${r.code.toUpperCase()}</span>`}
    `;
    el.addEventListener("click", () => {
      addChip(r.type === "region" ? r.code.toUpperCase()
                                  : r.name);
      $("loc-input").value = "";
      suggest.classList.add("hidden");
    });
    suggest.appendChild(el);
  });
  suggest.classList.remove("hidden");
}

function addChip(value) {
  if (state.filter.includes(value)) return;
  state.filter.push(value);
  renderChips();
}

function renderChips() {
  const wrap = $("loc-chips");
  wrap.innerHTML = "";
  if (!state.filter.length) {
    wrap.innerHTML = '<span class="chips-empty">No filter — accepts any location.</span>';
    return;
  }
  state.filter.forEach((v, i) => {
    const c = document.createElement("span");
    c.className = "chip";
    c.innerHTML = `${esc(v)}<button title="Remove">✕</button>`;
    c.querySelector("button").addEventListener("click", () => {
      state.filter.splice(i, 1); renderChips();
    });
    wrap.appendChild(c);
  });
}


/* ═══════════════════════════════════════════════════════
   SAVE
   ═══════════════════════════════════════════════════════ */
async function saveTask() {
  const err = $("wizard-error");
  err.classList.add("hidden");

  const okUrls = state.urls.filter(u => u.status === "ok").map(u => u.url);
  if (!okUrls.length) {
    return showErr("Add at least one supported URL.");
  }
  if (!state.editingId && !state.cvFile) {
    return showErr("Resume PDF is required.");
  }

  const fd = new FormData();
  if (state.cvFile) fd.append("file", state.cvFile);
  fd.append("name",            $("f-name").value.trim());
  fd.append("urls",            JSON.stringify(okUrls));
  fd.append("cron_hour",       $("f-hour").value);
  fd.append("cron_minute",     $("f-minute").value);
  fd.append("cron_weekdays",   $("f-weekdays").value);
  fd.append("location_filter", JSON.stringify(state.filter));

  const tgToken = $("f-tg-token").value.trim();
  const tgChat  = $("f-tg-chat").value.trim();
  if (tgToken) fd.append("telegram_token", tgToken);
  if (tgChat)  fd.append("telegram_chat_id", tgChat);

  const url    = state.editingId ? API.task(state.editingId) : API.tasks;
  const method = state.editingId ? "PUT" : "POST";

  const resp = await fetch(url, { method, body: fd });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) return showErr(data.error || `HTTP ${resp.status}`);

  await refreshList();
}


/* ═══════════════════════════════════════════════════════
   HELPERS
   ═══════════════════════════════════════════════════════ */
function switchView(v) {
  state.view = v;
  $("view-list").classList.toggle("hidden",   v !== "list");
  $("view-wizard").classList.toggle("hidden", v !== "wizard");
}

function showErr(msg) {
  const err = $("wizard-error");
  err.textContent = msg;
  err.classList.remove("hidden");
}

async function fetchJson(url, opts = {}) {
  try {
    const r = await fetch(url, opts);
    return await r.json();
  } catch (e) {
    console.error(e);
    return null;
  }
}

function pad(n)   { return String(n ?? 0).padStart(2, "0"); }
function esc(s)   { return String(s ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function fmtTime(t) {
  try { return new Date(t).toLocaleString(); } catch { return ""; }
}
