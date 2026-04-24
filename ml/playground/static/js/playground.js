/* =============================================
   ML Playground — Frontend v2
============================================= */

const API = {
  analyze:  "/ml/analyze",
  feedback: "/ml/feedback",
  stats:    "/ml/stats",
};

let cvFile       = null;
let lastFeatures = null;
let lastMeta     = null;
let verdictLabel = null;
let currentMode  = "hybrid";

// ── DOM ───────────────────────────────────────
const dropZone     = document.getElementById("drop-zone");
const fileInput    = document.getElementById("file-input");
const dropIcon     = document.getElementById("drop-icon");
const dropText     = document.getElementById("drop-text");
const jobUrlInput  = document.getElementById("job-url");
const btnAnalyze   = document.getElementById("btn-analyze");
const btnLabel     = document.getElementById("btn-label");
const btnSpinner   = document.getElementById("btn-spinner");
const analyzeError = document.getElementById("analyze-error");
const cardResults  = document.getElementById("card-results");
const resultsBody  = document.getElementById("results-body");
const placeholder  = document.getElementById("results-placeholder");
const cardFeedback = document.getElementById("card-feedback");
const verdictMatch = document.getElementById("verdict-match");
const verdictNo    = document.getElementById("verdict-nomatch");
const relevanceSec = document.getElementById("relevance-section");
const scoreSlider  = document.getElementById("score-slider");
const scoreVal     = document.getElementById("score-val");
const btnSubmit    = document.getElementById("btn-submit");
const submitResult = document.getElementById("submit-result");
const pillDot      = document.getElementById("pill-dot");
const pillLabel    = document.getElementById("pill-label");
const statsBody    = document.getElementById("stats-body");


/* ═══ UPLOAD ════════════════════════════════════════════════════════════════ */

dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("dragover",  e => { e.preventDefault(); dropZone.classList.add("drag-over"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", e => {
  e.preventDefault(); dropZone.classList.remove("drag-over");
  if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files[0]) setFile(fileInput.files[0]); });

function setFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    dropZone.className = "drop-zone state-err";
    dropIcon.innerHTML = svgX();
    dropText.textContent = "Only PDF files supported";
    cvFile = null; updateBtn(); return;
  }
  cvFile = file;
  dropZone.className = "drop-zone state-ok";
  dropIcon.innerHTML = svgCheck();
  dropText.textContent = file.name;
  updateBtn();
}

jobUrlInput.addEventListener("input", updateBtn);

function updateBtn() {
  btnAnalyze.disabled = !(cvFile && jobUrlInput.value.trim().startsWith("http"));
}


/* ═══ MODE SELECTOR (injected below URL input) ═══════════════════════════════ */

document.addEventListener("DOMContentLoaded", () => {
  const modeWrap = document.createElement("div");
  modeWrap.className = "mode-selector";
  modeWrap.innerHTML = `
    <span class="mode-label">Scoring mode:</span>
    ${["hybrid","dense","lexical"].map(m =>
      `<button class="mode-btn ${m==="hybrid"?"active":""}" data-mode="${m}">${m}</button>`
    ).join("")}
  `;
  jobUrlInput.closest(".field-group").after(modeWrap);

  modeWrap.querySelectorAll(".mode-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      currentMode = btn.dataset.mode;
      modeWrap.querySelectorAll(".mode-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });
});


/* ═══ ANALYZE ═══════════════════════════════════════════════════════════════ */

btnAnalyze.addEventListener("click", async () => {
  const url = jobUrlInput.value.trim();
  if (!cvFile || !url) return;

  setLoading(true);
  analyzeError.classList.add("hidden");
  cardResults.classList.add("hidden");
  cardFeedback.classList.add("hidden");
  placeholder.style.display = "flex";
  resetFeedback();

  const fd = new FormData();
  fd.append("file", cvFile);
  fd.append("job_url", url);
  fd.append("mode", currentMode);

  try {
    const resp = await fetch(API.analyze, { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) { showError(data.error || "Analysis failed"); return; }

    lastFeatures = data._features_cache;
    lastMeta     = data._meta;

    renderResults(data);
    placeholder.style.display = "none";
    cardResults.classList.remove("hidden");
    cardFeedback.classList.remove("hidden");
    if (window.innerWidth < 800) cardResults.scrollIntoView({ behavior: "smooth", block: "start" });

  } catch (e) { showError("Network error: " + e.message); }
  finally { setLoading(false); }
});

function setLoading(on) {
  btnAnalyze.disabled = on;
  btnLabel.classList.toggle("hidden", on);
  btnSpinner.classList.toggle("hidden", !on);
}

function showError(msg) {
  analyzeError.textContent = "✕ " + msg;
  analyzeError.classList.remove("hidden");
}


/* ═══ RENDER RESULTS ════════════════════════════════════════════════════════ */

function renderResults(data) {
  const { job, prediction, features, feature_groups, matched_keywords, missing_keywords: missing } = data;
  const score = Math.round((prediction.score || 0) * 100);
  const conf  = Math.round((prediction.confidence || 0) * 100);
  const src   = prediction.source || "heuristic";

  const gaugeColor = score >= 68 ? "#467341" : score >= 42 ? "#fc5603" : "#c62828";
  const R = 28, C = 2 * Math.PI * R;
  const dashOff = C * (1 - (prediction.score || 0));

  // Feature groups HTML
  let groupsHtml = "";
  if (feature_groups && Object.keys(feature_groups).length) {
    groupsHtml = Object.entries(feature_groups).map(([groupName, feats]) => {
      const bars = Object.entries(feats).map(([name, val]) => {
        const pct = Math.round(val * 100);
        const color = name.includes("missing") || name.includes("gap")
          ? (pct < 35 ? "#467341" : pct < 65 ? "#fc5603" : "#c62828")
          : (pct >= 60 ? "#467341" : pct >= 35 ? "#fc5603" : "#c62828");
        return `<div class="feat-row">
          <span class="feat-name">${esc(name.replace(/_/g," "))}</span>
          <div class="feat-track"><div class="feat-fill" style="width:${pct}%;background:${color}"></div></div>
          <span class="feat-val">${pct}%</span>
        </div>`;
      }).join("");
      return `<div class="feat-group">
        <div class="feat-group-title">${esc(groupName)}</div>
        ${bars}
      </div>`;
    }).join("");
  } else if (features) {
    // Flat features fallback
    groupsHtml = `<div class="feat-group"><div class="feat-group-title">Features</div>` +
      Object.entries(features).map(([name, val]) => {
        const pct = Math.round(val * 100);
        return `<div class="feat-row">
          <span class="feat-name">${esc(name.replace(/_/g," "))}</span>
          <div class="feat-track"><div class="feat-fill" style="width:${pct}%;background:#32567a"></div></div>
          <span class="feat-val">${pct}%</span>
        </div>`;
      }).join("") + `</div>`;
  }

  // matched_keywords and missing_keywords are now [{word, score, category, freq}]
  // or plain strings (fallback) — handle both
  const matchedChips = (matched_keywords || []).slice(0, 30).map(k => {
    const word = k.word || k;
    const cat  = k.category || "keyword";
    return `<span class="kw-chip matched cat-${esc(cat)}" title="${esc(cat)} · freq:${k.freq||1}">${esc(word)}</span>`;
  }).join("");
  const missingChips = (missing || []).slice(0, 30).map(k => {
    const word = k.word || k;
    const cat  = k.category || "keyword";
    return `<span class="kw-chip missing cat-${esc(cat)}" title="${esc(cat)} · freq:${k.freq||1}">${esc(word)}</span>`;
  }).join("");

  resultsBody.innerHTML = `
    <div class="job-header">
      ${job.company ? `<div class="job-company">${esc(job.company)}${job.location ? " · " + esc(job.location) : ""}</div>` : ""}
      <div class="job-title">
        <a href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title || "Untitled Job")}</a>
      </div>
      <div class="mode-badge">mode: ${esc(data.mode || currentMode)} · source: ${esc(src)}</div>
    </div>

    <div class="score-gauge">
      <div class="gauge-circle">
        <svg class="gauge-svg" width="72" height="72" viewBox="0 0 72 72">
          <circle class="gauge-track" cx="36" cy="36" r="${R}"/>
          <circle class="gauge-fill" cx="36" cy="36" r="${R}"
            stroke="${gaugeColor}"
            stroke-dasharray="${C.toFixed(2)}"
            stroke-dashoffset="${dashOff.toFixed(2)}"/>
        </svg>
        <div class="gauge-label">
          <span class="gauge-pct" style="color:${gaugeColor}">${score}%</span>
          <span class="gauge-src">${esc(src)}</span>
        </div>
      </div>
      <div class="gauge-info">
        <div class="gauge-info-title">Match Score</div>
        <div style="font-size:.78rem;color:var(--g600);line-height:1.5">${scoreVerdict(score)}</div>
        <div class="gauge-confidence">Confidence: ${conf}%</div>
      </div>
    </div>

    <div class="features-section">
      <div class="features-title">Feature Breakdown</div>
      <div class="feature-groups">${groupsHtml}</div>
    </div>

    ${matchedChips ? `
    <div class="kw-section">
      <div class="kw-title matched">✓ CV keywords found in job <span class="kw-count">(${(matched_keywords||[]).length})</span></div>
      <div class="kw-cloud">${matchedChips}</div>
    </div>` : ""}

    ${missingChips ? `
    <div class="kw-section">
      <div class="kw-title missing">✕ Job keywords missing from CV <span class="kw-count">(${(missing||[]).length})</span></div>
      <div class="kw-cloud">${missingChips}</div>
    </div>` : ""}

    ${job.desc_preview ? `
    <div class="kw-section">
      <div class="features-title">Job Description Preview</div>
      <div class="desc-preview">${esc(job.desc_preview)}</div>
    </div>` : ""}
  `;
}

function scoreVerdict(s) {
  if (s >= 75) return "Strong match — profile aligns well.";
  if (s >= 55) return "Decent match — worth applying, some gaps.";
  if (s >= 38) return "Partial match — significant skill or seniority gaps.";
  return "Weak match — role requires a different profile.";
}


/* ═══ FEEDBACK ══════════════════════════════════════════════════════════════ */

verdictMatch.addEventListener("click",   () => setVerdict(1));
verdictNo.addEventListener("click",     () => setVerdict(0));

function setVerdict(label) {
  verdictLabel = label;
  verdictMatch.classList.toggle("active",   label === 1);
  verdictNo.classList.toggle("active",      label === 0);
  relevanceSec.classList.remove("hidden");
  submitResult.classList.add("hidden");
}

scoreSlider.addEventListener("input", () => { scoreVal.textContent = scoreSlider.value; });

btnSubmit.addEventListener("click", async () => {
  if (verdictLabel === null || !lastFeatures) return;
  btnSubmit.disabled = true;
  btnSubmit.textContent = "Submitting…";
  submitResult.classList.add("hidden");

  try {
    const resp = await fetch(API.feedback, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        features: lastFeatures,
        label:    verdictLabel,
        score:    parseInt(scoreSlider.value),
        meta:     lastMeta || {},
      }),
    });
    const data = await resp.json();
    submitResult.classList.remove("hidden", "ok", "err");
    if (!resp.ok || data.error) {
      submitResult.classList.add("err");
      submitResult.textContent = "✕ " + (data.error || "Failed");
    } else {
      submitResult.classList.add("ok");
      const t = data.training || {};
      submitResult.innerHTML =
        `✓ Saved! ${t.note || ""}<br>` +
        `Samples: ${t.n_samples} · ✓${t.n_match||0} · ✕${t.n_no_match||0}` +
        (t.train_accuracy ? ` · Acc: ${t.train_accuracy}%` : "");
      loadStats();
    }
  } catch(e) {
    submitResult.classList.remove("hidden"); submitResult.classList.add("err");
    submitResult.textContent = "✕ " + e.message;
  } finally {
    btnSubmit.disabled = false;
    btnSubmit.textContent = "Submit & Train";
  }
});

function resetFeedback() {
  verdictLabel = null;
  verdictMatch.classList.remove("active");
  verdictNo.classList.remove("active");
  relevanceSec.classList.add("hidden");
  submitResult.classList.add("hidden");
  scoreSlider.value = 3; scoreVal.textContent = "3";
}


/* ═══ STATS ═════════════════════════════════════════════════════════════════ */

async function loadStats() {
  try {
    const resp = await fetch(API.stats);
    const data = await resp.json();
    renderStats(data);
    pillDot.className = "pill-dot " + (data.model_ready ? "ok" : "heur");
    pillLabel.textContent = data.model_ready
      ? `ML · ${data.n_samples} samples`
      : `Heuristic · ${data.n_samples}/${data.min_samples_for_ml}`;
  } catch(e) {
    statsBody.innerHTML = `<div class="stats-placeholder">Could not load stats</div>`;
  }
}

function renderStats(s) {
  const acc  = s.train_accuracy != null ? `${s.train_accuracy}%` : "—";
  const toGo = Math.max(0, s.min_samples_for_ml - s.n_samples);
  let note = "";
  if (s.model_ready)
    note = `<div class="stats-note ready">✓ ML active · ${acc} train accuracy</div>`;
  else if (!s.sklearn_available)
    note = `<div class="stats-note heur">⚠ scikit-learn missing<br><code>pip install scikit-learn numpy joblib sentence-transformers</code></div>`;
  else if (toGo > 0)
    note = `<div class="stats-note heur">⟳ Need ${toGo} more labelled samples to activate ML</div>`;
  else
    note = `<div class="stats-note heur">⟳ Need both match + no-match examples</div>`;

  statsBody.innerHTML = `
    <div class="stats-grid">
      <div class="stat-box"><div class="stat-val">${s.n_samples}</div><div class="stat-label">Samples</div></div>
      <div class="stat-box"><div class="stat-val" style="color:var(--green)">${s.n_match}</div><div class="stat-label">Match</div></div>
      <div class="stat-box"><div class="stat-val" style="color:var(--red)">${s.n_no_match}</div><div class="stat-label">No Match</div></div>
      <div class="stat-box"><div class="stat-val">${acc}</div><div class="stat-label">Train Acc</div></div>
    </div>
    ${note}`;
}


/* ═══ SVG ICONS ══════════════════════════════════════════════════════════════ */
function svgCheck() {
  return `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>`;
}
function svgX() {
  return `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`;
}
function esc(s) {
  if (!s) return "";
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

/* ═══ INIT ═══════════════════════════════════════════════════════════════════ */
pillDot.classList.add("loading");
loadStats();
setInterval(loadStats, 30000);
