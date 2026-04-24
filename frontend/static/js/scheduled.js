/* ============================================
   Scheduled Search — Wizard JS
============================================= */

const S_API = {
  task:             "/scheduler/task",
  validateUrls:     "/scheduler/validate/urls",
  validateTelegram: "/scheduler/validate/telegram",
  lastResults:      "/scheduler/last-results",
  jobFeedback:      "/scheduler/job-feedback",
  runNow:           "/scheduler/task/run-now",
  updateTelegram:   "/scheduler/task/telegram",
};

// ── State ─────────────────────────────────────
let s1CvFile    = null;
let s1CvData    = null;
let urlEntries  = [];   // [{id, url, status}]
let currentTask = null;
let s2Results   = [];   // preview results

// ── DOM ───────────────────────────────────────
const $noTask   = document.getElementById("no-task");
const $wizard   = document.getElementById("wizard");
const $existing = document.getElementById("existing-task");

// Step 1
const s1Drop    = document.getElementById("s1-drop");
const s1File    = document.getElementById("s1-file");
const s1Icon    = document.getElementById("s1-icon");
const s1Text    = document.getElementById("s1-drop-text");
const s1Status  = document.getElementById("s1-cv-status");
const s1Weekdays= document.getElementById("s1-weekdays");
const s1Hour    = document.getElementById("s1-hour");
const s1Minute  = document.getElementById("s1-minute");
const s1Next    = document.getElementById("s1-next");
const s1Error   = document.getElementById("s1-error");
const urlList   = document.getElementById("url-list");
const btnAddUrl = document.getElementById("btn-add-url");

// Step 2
const s2Loading = document.getElementById("s2-loading");
const s2Results_el = document.getElementById("s2-results");
const s2LoadText = document.getElementById("s2-loading-text");

// Step 3
const s3Token   = document.getElementById("s3-token");
const s3Chat    = document.getElementById("s3-chat");
const s3Status  = document.getElementById("s3-status");

let currentStep = 1;

/* ═══ INIT ═══════════════════════════════════════════════════════════════════ */

// Fill hour selector
for (let h = 0; h < 24; h++) {
  const opt = document.createElement("option");
  opt.value = h;
  opt.textContent = String(h).padStart(2, "0");
  if (h === 9) opt.selected = true;
  s1Hour.appendChild(opt);
}

// Load existing task on page load
(async () => {
  try {
    const resp = await fetch(S_API.task);
    const task = await resp.json();
    if (task) {
      currentTask = task;
      showExistingTask(task);
    } else {
      showNoTask();
    }
  } catch (e) {
    showNoTask();
  }
})();

/* ═══ NO TASK ════════════════════════════════════════════════════════════════ */

function showNoTask() {
  $noTask.classList.remove("hidden");
  $wizard.classList.add("hidden");
  $existing.classList.add("hidden");
}

document.getElementById("btn-create-task")?.addEventListener("click", () => {
  showWizard(1);
});

/* ═══ EXISTING TASK ══════════════════════════════════════════════════════════ */

function showExistingTask(task) {
  $noTask.classList.add("hidden");
  $wizard.classList.add("hidden");
  $existing.classList.remove("hidden");

  document.getElementById("task-subtitle").textContent =
    `${task.urls?.length || 0} URL(s) · created ${fmtDate(task.created_at)}`;

  const dow = task.cron_weekdays || "mon-fri";
  const hh  = String(task.cron_hour || 0).padStart(2, "0");
  const mm  = String(task.cron_minute || 0).padStart(2, "0");
  document.getElementById("meta-schedule").textContent = `⏰ ${dow} ${hh}:${mm} UTC`;
  document.getElementById("meta-tg").textContent = task.telegram_configured
    ? "✓ Telegram connected"
    : "⚠ No Telegram";
  const nextRun = task.next_run;
  document.getElementById("meta-next").textContent = nextRun
    ? `Next: ${fmtDate(nextRun)}`
    : "Not scheduled";

  loadLastResults();
}

async function loadLastResults() {
  try {
    const resp = await fetch(S_API.lastResults);
    const data = await resp.json();
    const jobs = data.results || [];
    const el   = document.getElementById("last-results-list");
    const empty= document.getElementById("results-empty");
    const lrt  = document.getElementById("last-run-time");

    if (data.last_run_at) {
      lrt.textContent = `· last run: ${fmtDate(data.last_run_at)}`;
    }

    if (!jobs.length) {
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");
    el.innerHTML = "";
    jobs.forEach((job, i) => el.appendChild(buildSchedCard(job, i)));

    // Attach feedback listeners
    el.querySelectorAll(".job-match-btn").forEach(btn => {
      btn.addEventListener("click", () => handleSchedFeedback(btn));
    });
  } catch (e) { /* silent */ }
}

document.getElementById("btn-delete-task")?.addEventListener("click", async () => {
  if (!confirm("Delete the scheduled task? This cannot be undone.")) return;
  await fetch(S_API.task, { method: "DELETE" });
  currentTask = null;
  showNoTask();
});

document.getElementById("btn-edit-task")?.addEventListener("click", () => {
  showWizard(1);
});

document.getElementById("btn-run-now")?.addEventListener("click", async () => {
  const btn = document.getElementById("btn-run-now");
  btn.disabled = true;
  btn.textContent = "Running…";
  await fetch(S_API.runNow, { method: "POST" });
  btn.textContent = "Triggered! Reloading in 5s…";
  setTimeout(() => location.reload(), 5000);
});

/* ═══ WIZARD ═════════════════════════════════════════════════════════════════ */

function showWizard(step) {
  $noTask.classList.add("hidden");
  $existing.classList.add("hidden");
  $wizard.classList.remove("hidden");
  addDefaultUrl();
  goToStep(step);
}

function goToStep(n) {
  currentStep = n;
  [1, 2, 3].forEach(i => {
    document.getElementById(`step-${i}`).classList.toggle("hidden", i !== n);
    const dot = document.querySelector(`.step-dot[data-step="${i}"]`);
    dot.classList.toggle("active", i === n);
    dot.classList.toggle("done",   i < n);
  });
}

/* STEP 1 — navigation */
document.getElementById("s1-next")?.addEventListener("click", async () => {
  if (!validateStep1()) return;
  await saveStep1();
  goToStep(2);
  runStep2Preview();
});

document.getElementById("s2-back")?.addEventListener("click", () => goToStep(1));
document.getElementById("s2-next")?.addEventListener("click", () => goToStep(3));
document.getElementById("s3-back")?.addEventListener("click", () => goToStep(2));
document.getElementById("s3-skip")?.addEventListener("click", () => finishWizard(false));
document.getElementById("s3-finish")?.addEventListener("click", () => finishWizard(true));

/* ── Step 1: CV upload ────────────────────────────────────────────────────── */

s1Drop.addEventListener("click", () => s1File.click());
s1Drop.addEventListener("dragover", e => { e.preventDefault(); s1Drop.classList.add("drag-over"); });
s1Drop.addEventListener("dragleave", () => s1Drop.classList.remove("drag-over"));
s1Drop.addEventListener("drop", e => {
  e.preventDefault(); s1Drop.classList.remove("drag-over");
  if (e.dataTransfer.files[0]) handleCvFile(e.dataTransfer.files[0]);
});
s1File.addEventListener("change", () => { if (s1File.files[0]) handleCvFile(s1File.files[0]); });

async function handleCvFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    setCvState("error", "Only PDF supported"); return;
  }
  setCvState("loading", `Parsing ${file.name}…`);
  s1CvFile = file;

  const fd = new FormData();
  fd.append("file", file);
  try {
    const resp = await fetch("/api/parse-cv", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      setCvState("error", data.error || "Parse failed");
      s1CvFile = null; s1CvData = null;
    } else {
      s1CvData = data;
      setCvState("ok", `${file.name} · ${data.buzzwords?.length || 0} keywords`);
    }
  } catch (e) {
    setCvState("error", e.message);
  }
  updateS1Next();
}

function setCvState(state, msg) {
  s1Drop.className = "drop-zone" + (state === "ok" ? " state-ok" : state === "error" ? " state-err" : "");
  s1Status.textContent = msg;
  s1Status.style.color = state === "error" ? "#c62828" : state === "ok" ? "var(--green)" : "var(--gray-400)";
  s1Icon.innerHTML = state === "ok"
    ? `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>`
    : `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 12 15 15"/></svg>`;
  s1Text.textContent = state === "ok" ? file?.name || msg : (state === "loading" ? msg : "Drop PDF or click");
}

/* ── Step 1: URL management ───────────────────────────────────────────────── */

function addDefaultUrl() {
  if (!urlList.children.length) addUrlEntry("");
}

btnAddUrl?.addEventListener("click", () => addUrlEntry(""));

let urlCounter = 0;

function addUrlEntry(val = "") {
  const id = ++urlCounter;
  const entry = document.createElement("div");
  entry.className = "url-entry";
  entry.id = `url-entry-${id}`;
  entry.innerHTML = `
    <input type="url" class="text-input url-inp" data-id="${id}"
      placeholder="https://www.amazon.jobs/de/search?base_query=SDET"
      value="${esc(val)}" autocomplete="off" spellcheck="false"/>
    <span class="url-status" id="url-st-${id}"></span>
    <button class="btn-remove-url" data-id="${id}" title="Remove">✕</button>`;
  urlList.appendChild(entry);

  const inp = entry.querySelector(".url-inp");
  let timer = null;
  inp.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => validateUrlEntry(id, inp.value.trim()), 500);
  });
  if (val) validateUrlEntry(id, val);

  entry.querySelector(".btn-remove-url").addEventListener("click", () => {
    entry.remove();
    updateS1Next();
  });
}

async function validateUrlEntry(id, url) {
  const st = document.getElementById(`url-st-${id}`);
  if (!url) { st.textContent = ""; st.className = "url-status"; updateS1Next(); return; }
  st.textContent = "checking…"; st.className = "url-status checking";

  try {
    const resp = await fetch("/api/validate-url", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await resp.json();
    if (!data.valid) {
      st.textContent = "✕ Invalid URL"; st.className = "url-status err";
    } else if (!data.supported) {
      st.textContent = "💀 Not supported"; st.className = "url-status skull";
    } else {
      st.textContent = `✓ ${data.site?.name || "OK"}`; st.className = "url-status ok";
    }
  } catch (e) {
    st.textContent = "✕ error"; st.className = "url-status err";
  }
  updateS1Next();
}

function getValidUrls() {
  return [...urlList.querySelectorAll(".url-inp")]
    .map(inp => inp.value.trim())
    .filter(u => u && u.startsWith("http"));
}

function validateStep1() {
  const urls = getValidUrls();
  if (!s1CvData) { showS1Error("Upload a PDF resume first"); return false; }
  if (!urls.length) { showS1Error("Add at least one URL"); return false; }
  // Check that at least one URL has 'ok' status
  const hasOk = [...urlList.querySelectorAll(".url-status.ok")].length > 0;
  if (!hasOk) { showS1Error("At least one URL must be a supported site"); return false; }
  hideS1Error();
  return true;
}

function showS1Error(msg) { s1Error.textContent = msg; s1Error.classList.remove("hidden"); }
function hideS1Error()    { s1Error.classList.add("hidden"); }

function updateS1Next() {
  const hasOkUrl = [...urlList.querySelectorAll(".url-status.ok")].length > 0;
  s1Next.disabled = !(s1CvData && hasOkUrl);
}

async function saveStep1() {
  // Create the task with step 1 data
  const fd = new FormData();
  if (s1CvFile) fd.append("file", s1CvFile);
  fd.append("urls", JSON.stringify(getValidUrls()));
  fd.append("cron_hour",     s1Hour.value);
  fd.append("cron_minute",   s1Minute.value);
  fd.append("cron_weekdays", s1Weekdays.value);
  try {
    const resp = await fetch(S_API.task, { method: "POST", body: fd });
    const data = await resp.json();
    currentTask = data.task;
  } catch (e) { console.error("saveStep1:", e); }
}

/* ── Step 2: Preview & feedback ───────────────────────────────────────────── */

async function runStep2Preview() {
  s2Loading.classList.remove("hidden");
  s2Results_el.classList.add("hidden");
  s2LoadText.textContent = "Fetching sample jobs from your URLs…";

  try {
    const urls = getValidUrls();
    const resp = await fetch(S_API.validateUrls, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls, cv_data: s1CvData }),
    });
    const data = await resp.json();
    s2Results = data.results || [];
    renderStep2(s2Results);
  } catch (e) {
    s2LoadText.textContent = `Error: ${e.message}`;
  } finally {
    s2Loading.classList.add("hidden");
  }
}

function renderStep2(results) {
  s2Results_el.innerHTML = "";
  if (!results.length) {
    s2Results_el.innerHTML = `<div class="empty-state">No results to show</div>`;
    s2Results_el.classList.remove("hidden");
    return;
  }
  results.forEach(r => {
    const block = document.createElement("div");
    block.className = "preview-url-block";
    const jobs = r.jobs || [];
    block.innerHTML = `
      <div class="preview-url-head">
        <span class="preview-url-name">${esc(r.url)}</span>
        <span class="preview-count">${r.error ? "✕ " + esc(r.error) : jobs.length + " jobs"}</span>
      </div>
      <div class="preview-jobs" id="pjobs-${esc(r.url)}"></div>`;
    s2Results_el.appendChild(block);

    const jContainer = block.querySelector(".preview-jobs");
    jobs.forEach((job, i) => {
      const card = buildSchedCard(job, i, `p-${esc(r.url)}-${i}`);
      jContainer.appendChild(card);
    });
  });

  s2Results_el.querySelectorAll(".job-match-btn").forEach(btn => {
    btn.addEventListener("click", () => handleSchedFeedback(btn));
  });
  s2Results_el.classList.remove("hidden");
}

/* ── Step 3: Telegram ─────────────────────────────────────────────────────── */

document.getElementById("s3-validate")?.addEventListener("click", async () => {
  const token   = s3Token.value.trim();
  const chat_id = s3Chat.value.trim();
  s3Status.textContent = "Checking…";
  s3Status.style.color = "var(--gray-400)";

  try {
    const resp = await fetch(S_API.validateTelegram, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, chat_id }),
    });
    const data = await resp.json();
    s3Status.textContent = data.message;
    s3Status.style.color = data.ok ? "var(--green)" : "#c62828";
  } catch (e) {
    s3Status.textContent = "Connection error: " + e.message;
    s3Status.style.color = "#c62828";
  }
});

async function finishWizard(withTelegram) {
  if (withTelegram && (s3Token.value.trim() || s3Chat.value.trim())) {
    await fetch(S_API.updateTelegram, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        telegram_token:   s3Token.value.trim(),
        telegram_chat_id: s3Chat.value.trim(),
      }),
    });
  }

  // Reload task and show existing task view
  const resp = await fetch(S_API.task);
  const task = await resp.json();
  currentTask = task;
  if (task) showExistingTask(task);
  else showNoTask();
}

/* ═══ SHARED: JOB CARD + FEEDBACK ═══════════════════════════════════════════ */

function buildSchedCard(job, i, prefix = "") {
  const card = document.createElement("div");
  card.className = "sched-result-card";
  const cardId = `scard-${prefix}-${i}`;
  card.id = cardId;

  const score    = job.score || 0;
  const scoreColor = score >= 68 ? "var(--green)" : score >= 42 ? "var(--orange)" : "#c62828";
  const meta     = [job.company, job.location].filter(Boolean).join(" · ");
  const featAttr = esc(JSON.stringify(job.raw_features || []));
  const metaAttr = esc(JSON.stringify({ job_title: job.title, job_url: job.url, score }));

  card.innerHTML = `
    <div style="display:flex;align-items:center;gap:.5rem;margin-bottom:.35rem">
      <span style="background:${scoreColor};color:white;border-radius:100px;padding:.1rem .5rem;font-size:.68rem;font-weight:700">● ${score}%</span>
      <span style="font-family:var(--font-display);font-size:.88rem;font-weight:600">
        <a href="${esc(job.url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(job.title || "Unknown")}</a>
      </span>
    </div>
    ${meta ? `<div style="font-size:.7rem;color:var(--gray-400);margin-bottom:.5rem">${esc(meta)}</div>` : ""}
    <div class="card-actions">
      <button class="job-match-btn btn-job-match" data-label="1"
        data-features="${featAttr}" data-meta="${metaAttr}" data-card="${cardId}">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
        Match!
      </button>
      <button class="job-match-btn btn-job-unmatch" data-label="0"
        data-features="${featAttr}" data-meta="${metaAttr}" data-card="${cardId}">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
        Unmatch
      </button>
      <span class="feedback-inline" id="sfb-${cardId}"></span>
    </div>`;
  return card;
}

async function handleSchedFeedback(btn) {
  const label   = parseInt(btn.dataset.label);
  const cardId  = btn.dataset.card;
  const card    = document.getElementById(cardId);
  const fbEl    = document.getElementById(`sfb-${cardId}`);
  let features = [], meta = {};
  try { features = JSON.parse(btn.dataset.features || "[]"); } catch(e) {}
  try { meta     = JSON.parse(btn.dataset.meta     || "{}"); } catch(e) {}

  card.querySelectorAll(".job-match-btn").forEach(b => b.disabled = true);
  if (label === 1) {
    card.classList.add("card-matched");
    fbEl.innerHTML = `<span class="fb-ok">✓ Match!</span>`;
  } else {
    card.classList.add("card-unmatching");
    fbEl.innerHTML = `<span class="fb-remove">✕ Removed</span>`;
  }

  try {
    const resp = await fetch(S_API.jobFeedback, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label, raw_features: features, meta }),
    });
    const data = await resp.json();
    const t = data.training || {};
    if (label === 1) {
      fbEl.innerHTML = `<span class="fb-ok">✓ Match · ${t.n_samples || "?"} samples${t.train_accuracy ? " · " + t.train_accuracy + "%" : ""}</span>`;
    } else {
      setTimeout(() => {
        card.style.maxHeight = card.offsetHeight + "px";
        card.offsetHeight;
        card.style.maxHeight = "0";
        card.style.marginBottom = "0";
        card.style.overflow = "hidden";
        card.style.opacity  = "0";
        card.style.transition = "all .35s ease";
        setTimeout(() => card.remove(), 380);
      }, 600);
    }
  } catch (e) {
    fbEl.innerHTML = `<span class="fb-err">error</span>`;
    card.querySelectorAll(".job-match-btn").forEach(b => b.disabled = false);
  }
}

/* ═══ UTILS ══════════════════════════════════════════════════════════════════ */

function esc(str) {
  if (!str) return "";
  return String(str).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function fmtDate(ts) {
  if (!ts) return "";
  const d = new Date(typeof ts === "number" && ts < 1e12 ? ts * 1000 : ts);
  return d.toLocaleString("en-GB", { day:"2-digit", month:"short", hour:"2-digit", minute:"2-digit" });
}
