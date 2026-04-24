/* ============================================
   Scheduled Search — Frontend Logic
============================================= */

const API = {
  task:       "/schedule/api/task",
  create:     "/schedule/api/task",
  preview:    "/schedule/api/preview",
  tgValidate: "/schedule/api/telegram/validate",
  runNow:     "/schedule/api/run-now",
  results:    "/schedule/api/results",
  feedback:   "/schedule/api/feedback",
};

// ── State ─────────────────────────────────
let cvFile   = null;
let cvData   = null;
let urls     = [];          // [{url, status: "ok"|"err"|"checking"}]
let previewCache = {};      // url → jobs array

// ── DOM ───────────────────────────────────
const viewActive = document.getElementById("view-active");
const viewWizard = document.getElementById("view-wizard");
const taskPill   = document.getElementById("task-status-pill");


/* ═══════════════════════════════════════════
   INIT
═══════════════════════════════════════════ */

async function init() {
  // Fill hour select
  const selHour = document.getElementById("sel-hour");
  for (let h = 0; h < 24; h++) {
    const opt = document.createElement("option");
    opt.value = h;
    opt.textContent = String(h).padStart(2, "0");
    if (h === 9) opt.selected = true;
    selHour.appendChild(opt);
  }

  // Check for existing task
  try {
    const resp = await fetch(API.task);
    const data = await resp.json();
    if (data.task && data.task.active) {
      showActiveView(data.task, data.has_cv);
    } else {
      showWizard();
    }
  } catch (e) {
    showWizard();
  }
}

function showActiveView(task, has_cv) {
  viewActive.classList.remove("hidden");
  viewWizard.classList.add("hidden");
  renderTaskSummary(task, has_cv);
  loadResults();

  taskPill.innerHTML = `
    <div class="status-pill">
      <div class="status-dot active"></div>
      <span>Active · ${String(task.hour||9).padStart(2,"0")}:${String(task.minute||0).padStart(2,"0")} UTC</span>
    </div>`;
}

function showWizard(startStep = 1) {
  viewActive.classList.add("hidden");
  viewWizard.classList.remove("hidden");
  taskPill.innerHTML = `<div class="status-pill"><div class="status-dot idle"></div><span>No task</span></div>`;
  goToStep(startStep);
}

/* ═══════════════════════════════════════════
   STEP NAVIGATION
═══════════════════════════════════════════ */

function goToStep(n) {
  document.querySelectorAll(".wizard-step").forEach((el, i) => {
    el.classList.toggle("hidden", i + 1 !== n);
  });
  document.querySelectorAll(".step").forEach((el, i) => {
    el.classList.remove("active", "done");
    if (i + 1 < n) el.classList.add("done");
    if (i + 1 === n) el.classList.add("active");
  });
}

/* ═══════════════════════════════════════════
   STEP 1 — Setup
═══════════════════════════════════════════ */

// Drop zone
const dropZone = document.getElementById("drop-zone");
const fileInput = document.getElementById("file-input");
const dropIcon  = document.getElementById("drop-icon");
const dropText  = document.getElementById("drop-text");
const cvFeedback= document.getElementById("cv-feedback");

dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("dragover", e => { e.preventDefault(); dropZone.classList.add("drag-over"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", e => {
  e.preventDefault(); dropZone.classList.remove("drag-over");
  if (e.dataTransfer.files[0]) handleCVFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files[0]) handleCVFile(fileInput.files[0]); });

async function handleCVFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    setDropState("err", "Only PDF supported");
    cvFile = null; cvData = null;
    updateStep1Btn();
    return;
  }
  setDropState("loading", `Parsing ${file.name}…`);
  cvFile = file;

  const fd = new FormData();
  fd.append("file", file);
  try {
    const resp = await fetch("/api/parse-cv", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      setDropState("err", data.error || "Parse failed");
      cvData = null;
    } else {
      cvData = data;
      setDropState("ok", `✓ ${file.name} · ${data.buzzwords?.length || 0} keywords`);
    }
  } catch (e) {
    setDropState("err", `Network: ${e.message}`);
    cvData = null;
  }
  updateStep1Btn();
}

function setDropState(state, msg) {
  dropZone.className = "drop-zone" + (state === "ok" ? " ok" : state === "err" ? " err" : "");
  const icons = {
    loading: `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`,
    ok:  `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>`,
    err: `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
  };
  dropIcon.innerHTML = icons[state] || icons.loading;
  dropText.textContent = msg;
  cvFeedback.textContent = state === "ok" ? "" : "";
}

// URL management
const urlInput = document.getElementById("url-input");
const urlList  = document.getElementById("url-list");
const btnAdd   = document.getElementById("btn-add-url");

btnAdd.addEventListener("click", addUrl);
urlInput.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); addUrl(); } });

async function addUrl() {
  const val = urlInput.value.trim();
  if (!val) return;
  urlInput.value = "";

  const entry = { url: val, status: "checking" };
  urls.push(entry);
  renderUrlList();
  updateStep1Btn();

  // Validate
  try {
    const resp = await fetch("/api/validate-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: val }),
    });
    const data = await resp.json();
    entry.status = (data.valid && data.supported) ? "ok" : "err";
    entry.siteName = data.site?.name || "";
    entry.errorMsg = !data.valid ? data.error : (!data.supported ? "Not supported" : "");
  } catch (e) {
    entry.status = "err";
    entry.errorMsg = "Network error";
  }
  renderUrlList();
  updateStep1Btn();
}

function renderUrlList() {
  urlList.innerHTML = urls.map((entry, i) => {
    const badgeClass = entry.status === "ok" ? "url-badge-ok" : entry.status === "err" ? "url-badge-err" : "url-badge-checking";
    const badgeText  = entry.status === "ok" ? (entry.siteName || "✓ OK") : entry.status === "err" ? (entry.errorMsg || "✕") : "checking…";
    return `<div class="url-item">
      <span class="url-item-text" title="${esc(entry.url)}">${esc(entry.url)}</span>
      <span class="url-item-badge ${badgeClass}">${esc(badgeText)}</span>
      <button class="url-remove" onclick="removeUrl(${i})" title="Remove">✕</button>
    </div>`;
  }).join("");
}

function removeUrl(i) {
  urls.splice(i, 1);
  renderUrlList();
  updateStep1Btn();
}

function updateStep1Btn() {
  const hasCV   = !!cvData;
  const hasURLs = urls.some(u => u.status === "ok");
  const checking= urls.some(u => u.status === "checking");
  const btn = document.getElementById("btn-step1-next");
  btn.disabled = !hasCV || !hasURLs || checking;
}

// Next button — Step 1 → 2
document.getElementById("btn-step1-next").addEventListener("click", async () => {
  const step1Err = document.getElementById("step1-error");
  step1Err.classList.add("hidden");

  const hour   = parseInt(document.getElementById("sel-hour").value);
  const minute = parseInt(document.getElementById("sel-minute").value);
  const okUrls = urls.filter(u => u.status === "ok").map(u => u.url);

  // Create task on backend
  const fd = new FormData();
  fd.append("file", cvFile);
  fd.append("urls", JSON.stringify(okUrls));
  fd.append("hour", hour);
  fd.append("minute", minute);

  try {
    const resp = await fetch(API.create, { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      step1Err.textContent = data.error || "Failed";
      step1Err.classList.remove("hidden");
      return;
    }
    cvData = data.cv_data;
    goToStep(2);
    loadPreviewForAll(okUrls, cvData);
  } catch (e) {
    step1Err.textContent = "Network error: " + e.message;
    step1Err.classList.remove("hidden");
  }
});

/* ═══════════════════════════════════════════
   STEP 2 — Preview
═══════════════════════════════════════════ */

document.getElementById("btn-step2-back").addEventListener("click", () => goToStep(1));
document.getElementById("btn-step2-next").addEventListener("click", () => goToStep(3));

async function loadPreviewForAll(urlList, cv) {
  const tabsEl    = document.getElementById("preview-tabs");
  const contentEl = document.getElementById("preview-content");
  const loadingEl = document.getElementById("preview-loading");

  tabsEl.innerHTML    = "";
  contentEl.innerHTML = "";
  previewCache        = {};

  loadingEl.classList.remove("hidden");

  // Create tabs
  urlList.forEach((url, i) => {
    const tab = document.createElement("button");
    tab.className = "preview-tab loading" + (i === 0 ? " active" : "");
    tab.textContent = new URL(url).hostname;
    tab.dataset.url = url;
    tab.dataset.idx = i;
    tab.addEventListener("click", () => showPreviewTab(url));
    tabsEl.appendChild(tab);
  });

  // Fetch sequentially (polite)
  for (let i = 0; i < urlList.length; i++) {
    const url = urlList[i];
    try {
      const resp = await fetch(API.preview, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, cv_data: cv }),
      });
      const data = await resp.json();
      previewCache[url] = data.jobs || [];
    } catch (e) {
      previewCache[url] = [];
    }

    // Remove loading class from tab
    const tab = tabsEl.querySelector(`[data-url="${CSS.escape(url)}"]`);
    if (tab) tab.classList.remove("loading");

    // Show first URL's results automatically
    if (i === 0) showPreviewTab(url);
  }

  loadingEl.classList.add("hidden");
}

function showPreviewTab(url) {
  document.querySelectorAll(".preview-tab").forEach(t => {
    t.classList.toggle("active", t.dataset.url === url);
  });
  renderPreviewJobs(url);
}

function renderPreviewJobs(url) {
  const contentEl = document.getElementById("preview-content");
  const jobs = previewCache[url];

  if (!jobs) {
    contentEl.innerHTML = `<div class="placeholder">Loading…</div>`;
    return;
  }
  if (!jobs.length) {
    contentEl.innerHTML = `<div class="placeholder">No jobs found for this URL</div>`;
    return;
  }

  contentEl.innerHTML = `
    <div class="preview-url-label">${esc(url)}</div>
    ${jobs.map((job, i) => buildPreviewCard(job, i, url)).join("")}`;

  contentEl.querySelectorAll(".btn-feedback").forEach(btn => {
    btn.addEventListener("click", () => handlePreviewFeedback(btn));
  });
}

function buildPreviewCard(job, i, url) {
  const kws  = (job.matched_keywords || []).slice(0, 8);
  const meta = [job.company, job.location].filter(Boolean).map(esc).join(" · ");
  const feats = esc(JSON.stringify(job.raw_features || []));
  const metaJ = esc(JSON.stringify({ job_title: job.title, job_url: job.url, score: job.score }));

  return `<div class="result-card" id="prev-${url.slice(-6)}-${i}">
    <div class="result-score">● ${job.score}%</div>
    <div class="result-title"><a href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title)}</a></div>
    ${meta ? `<div class="result-meta">${meta}</div>` : ""}
    ${kws.length ? `<div class="result-kws">${kws.map(k => `<span class="kw-chip">${esc(k)}</span>`).join("")}</div>` : ""}
    <div class="card-actions">
      <button class="btn-match-sm green btn-feedback" data-label="1" data-features="${feats}" data-meta="${metaJ}" data-card="prev-${url.slice(-6)}-${i}">✓ Match!</button>
      <button class="btn-match-sm red   btn-feedback" data-label="0" data-features="${feats}" data-meta="${metaJ}" data-card="prev-${url.slice(-6)}-${i}">✕ Unmatch</button>
      <span class="fb-inline" id="fb-prev-${url.slice(-6)}-${i}"></span>
    </div>
  </div>`;
}

async function handlePreviewFeedback(btn) {
  const label   = parseInt(btn.dataset.label);
  const cardId  = btn.dataset.card;
  const card    = document.getElementById(cardId);
  const fbEl    = document.getElementById(`fb-${cardId}`);
  let features = [], meta = {};
  try { features = JSON.parse(btn.dataset.features || "[]"); } catch(e) {}
  try { meta     = JSON.parse(btn.dataset.meta || "{}"); } catch(e) {}

  card.querySelectorAll(".btn-feedback").forEach(b => b.disabled = true);

  if (label === 1) {
    card.classList.add("matched");
    fbEl.className = "fb-inline fb-ok";
    fbEl.textContent = "✓ Matched";
  } else {
    card.classList.add("unmatching");
    setTimeout(() => {
      card.style.transition = "max-height .4s, margin .4s, opacity .4s";
      card.style.overflow   = "hidden";
      card.style.maxHeight  = card.offsetHeight + "px";
      card.offsetHeight;
      card.style.maxHeight  = "0";
      card.style.marginBottom = "0";
      card.style.opacity    = "0";
      setTimeout(() => card.remove(), 450);
    }, 400);
  }

  try {
    await fetch(API.feedback, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label, raw_features: features, meta }),
    });
  } catch(e) { /* silent */ }
}


/* ═══════════════════════════════════════════
   STEP 3 — Telegram
═══════════════════════════════════════════ */

document.getElementById("btn-step3-back").addEventListener("click", () => goToStep(2));

document.getElementById("btn-tg-validate").addEventListener("click", async () => {
  const token  = document.getElementById("tg-token").value.trim();
  const chatId = document.getElementById("tg-chat-id").value.trim();
  const status = document.getElementById("tg-status");
  const btnLbl = document.getElementById("tg-btn-label");
  const spinner= document.getElementById("tg-spinner");

  if (!token || !chatId) {
    showTgStatus("err", "Enter both token and chat ID");
    return;
  }

  btnLbl.classList.add("hidden");
  spinner.classList.remove("hidden");
  status.classList.add("hidden");

  try {
    const resp = await fetch(API.tgValidate, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, chat_id: chatId }),
    });
    const data = await resp.json();
    if (data.ok) {
      showTgStatus("ok", `✓ Connected as @${data.bot_name}! Task activated. Check Telegram for the test message.`);
      setTimeout(() => {
        viewActive.classList.remove("hidden");
        viewWizard.classList.add("hidden");
        init();
      }, 2500);
    } else {
      showTgStatus("err", data.error || "Validation failed");
    }
  } catch (e) {
    showTgStatus("err", "Network error: " + e.message);
  } finally {
    btnLbl.classList.remove("hidden");
    spinner.classList.add("hidden");
  }
});

function showTgStatus(type, msg) {
  const el = document.getElementById("tg-status");
  el.className = "tg-status " + type;
  el.textContent = msg;
  el.classList.remove("hidden");
}


/* ═══════════════════════════════════════════
   ACTIVE TASK VIEW
═══════════════════════════════════════════ */

function renderTaskSummary(task, has_cv) {
  const body = document.getElementById("task-summary-body");
  const urlItems = (task.urls || []).map(u =>
    `<div class="ti-url" title="${esc(u)}">${esc(u)}</div>`).join("");

  const nextRun = task.hour != null
    ? `Daily at ${String(task.hour).padStart(2,"0")}:${String(task.minute||0).padStart(2,"0")} UTC`
    : "—";

  body.innerHTML = `
    <div class="task-info-row">
      <div class="task-info-item">
        <div class="ti-label">Schedule</div>
        <div class="ti-value">${esc(nextRun)}</div>
      </div>
      <div class="task-info-item">
        <div class="ti-label">URLs (${(task.urls||[]).length})</div>
        ${urlItems}
      </div>
      <div class="task-info-item">
        <div class="ti-label">Last Run</div>
        <div class="ti-value">${task.last_ran_at ? new Date(task.last_ran_at).toLocaleString() : "Never"}</div>
      </div>
      <div class="task-info-item">
        <div class="ti-label">Telegram</div>
        <div class="ti-value">${task.telegram_chat_id ? "✓ Connected" : "—"}</div>
      </div>
    </div>`;
}

async function loadResults() {
  const body = document.getElementById("last-results-body");
  const meta = document.getElementById("last-run-meta");
  try {
    const resp = await fetch(API.results);
    const data = await resp.json();

    if (data.ran_at) {
      meta.textContent = `· ${new Date(data.ran_at).toLocaleString()}`;
    }

    if (!data.jobs || !data.jobs.length) {
      body.innerHTML = `<div class="placeholder">${data.message === "no_new_jobs" ? "Ничего не найдено — новых вакансий нет" : "No results yet"}</div>`;
      return;
    }

    body.innerHTML = data.jobs.map((job, i) => buildActiveResultCard(job, i)).join("");
    body.querySelectorAll(".btn-feedback").forEach(btn => {
      btn.addEventListener("click", () => handleActiveFeedback(btn));
    });
  } catch (e) {
    body.innerHTML = `<div class="placeholder">Could not load results</div>`;
  }
}

function buildActiveResultCard(job, i) {
  const kws  = (job.matched_keywords || []).slice(0, 8);
  const meta = [job.company, job.location].filter(Boolean).map(esc).join(" · ");
  const feats= esc(JSON.stringify(job.raw_features || []));
  const metaJ= esc(JSON.stringify({ job_title: job.title, job_url: job.url, score: job.score }));

  return `<div class="result-card" id="active-card-${i}">
    <div class="result-score">● ${job.score}%</div>
    <div class="result-title"><a href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title)}</a></div>
    ${meta ? `<div class="result-meta">${meta}</div>` : ""}
    ${kws.length ? `<div class="result-kws">${kws.map(k => `<span class="kw-chip">${esc(k)}</span>`).join("")}</div>` : ""}
    <div class="card-actions">
      <button class="btn-match-sm green btn-feedback" data-label="1" data-features="${feats}" data-meta="${metaJ}" data-card="active-card-${i}">✓ Match!</button>
      <button class="btn-match-sm red   btn-feedback" data-label="0" data-features="${feats}" data-meta="${metaJ}" data-card="active-card-${i}">✕ Unmatch</button>
      <span class="fb-inline" id="fb-active-card-${i}"></span>
    </div>
  </div>`;
}

async function handleActiveFeedback(btn) {
  const label  = parseInt(btn.dataset.label);
  const cardId = btn.dataset.card;
  const card   = document.getElementById(cardId);
  const fbEl   = document.getElementById(`fb-${cardId}`);
  let features = [], meta = {};
  try { features = JSON.parse(btn.dataset.features || "[]"); } catch(e) {}
  try { meta     = JSON.parse(btn.dataset.meta || "{}"); } catch(e) {}

  card.querySelectorAll(".btn-feedback").forEach(b => b.disabled = true);

  if (label === 1) {
    card.classList.add("matched");
    fbEl.className = "fb-inline fb-ok";
    fbEl.textContent = "✓ Saved";
  } else {
    card.classList.add("unmatching");
    setTimeout(() => {
      card.style.overflow = "hidden";
      card.style.maxHeight = card.offsetHeight + "px";
      card.offsetHeight;
      card.style.transition = "max-height .4s, margin .4s, opacity .4s";
      card.style.maxHeight  = "0";
      card.style.marginBottom = "0";
      card.style.opacity = "0";
      setTimeout(() => card.remove(), 450);
    }, 400);
  }

  try {
    await fetch(API.feedback, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label, raw_features: features, meta }),
    });
  } catch(e) {}
}

// Run now / Edit / Delete
document.getElementById("btn-run-now").addEventListener("click", async () => {
  const status = document.getElementById("action-status");
  status.textContent = "Starting search…";
  try {
    const resp = await fetch(API.runNow, { method: "POST" });
    const data = await resp.json();
    status.textContent = data.ok ? "✓ Search started in background" : (data.error || "Failed");
    if (data.ok) setTimeout(() => loadResults(), 60000);
  } catch (e) {
    status.textContent = "Network error: " + e.message;
  }
});

document.getElementById("btn-edit-task").addEventListener("click", () => {
  showWizard(1);
});

document.getElementById("btn-delete-task").addEventListener("click", async () => {
  if (!confirm("Delete the scheduled task?")) return;
  try {
    await fetch(API.task, { method: "DELETE" });
    showWizard();
  } catch (e) {
    document.getElementById("action-status").textContent = "Delete failed: " + e.message;
  }
});


/* ═══════════════════════════════════════════
   UTILS
═══════════════════════════════════════════ */

function esc(s) {
  if (!s) return "";
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

// Boot
init();
