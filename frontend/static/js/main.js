/* ============================================
   CV MATCHER — Frontend Logic v4
   with ML scoring + per-job match/unmatch
============================================= */

const API = {
  parseCV:        "/api/parse-cv",
  match:          "/api/match",
  validateUrl:    "/api/validate-url",
  supportedSites: "/api/supported-sites",
  jobFeedback:    "/api/job-feedback",
};

// ── State ─────────────────────────────────────
let cvData       = null;
let urlValid     = false;
let urlSupported = false;

// ── DOM ───────────────────────────────────────
const dropZone         = document.getElementById("drop-zone");
const fileInput        = document.getElementById("file-input");
const dropIcon         = document.getElementById("drop-icon");
const dropLabel        = document.getElementById("drop-label");
const uploadFeedback   = document.getElementById("upload-feedback");
const jobsUrlInput     = document.getElementById("jobs-url");
const urlInputRow      = document.getElementById("url-input-row");
const urlBadge         = document.getElementById("url-badge");
const urlMsg           = document.getElementById("url-validation-msg");
const supportedSitesEl = document.getElementById("supported-sites");
const btnMatch         = document.getElementById("btn-match");
const btnLabel         = document.getElementById("btn-label");
const btnSpinner       = document.getElementById("btn-spinner");
const matchStatus      = document.getElementById("match-status");
const cardCV           = document.getElementById("card-cv");
const cvPreview        = document.getElementById("cv-preview");
const cardResults      = document.getElementById("card-results");
const resultsMeta      = document.getElementById("results-meta");
const resultsList      = document.getElementById("results-list");
const resultsCount     = document.getElementById("results-count");


// ── Site icons ────────────────────────────────
const ICONS = {
  amazon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none">
    <rect x="3" y="3" width="8" height="8" rx="1" fill="#ff9900"/>
    <rect x="13" y="3" width="8" height="8" rx="1" fill="#ff9900" opacity=".55"/>
    <rect x="3" y="13" width="8" height="8" rx="1" fill="#ff9900" opacity=".55"/>
    <rect x="13" y="13" width="8" height="8" rx="1" fill="#ff9900" opacity=".25"/>
  </svg>`,
  apple: `<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
    <path d="M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.8-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.37 2.83M13 3.5c.73-.83 1.94-1.46 2.94-1.5.13 1.17-.34 2.35-1.04 3.19-.69.85-1.83 1.51-2.95 1.42-.15-1.15.41-2.35 1.05-3.11z"/>
  </svg>`,
  error: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#c62828" stroke-width="2.5">
    <circle cx="12" cy="12" r="10"/>
    <line x1="12" y1="8" x2="12" y2="12"/>
    <circle cx="12" cy="16" r=".5" fill="#c62828" stroke="none"/>
  </svg>`,
  check: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#467341" stroke-width="2.5">
    <polyline points="20 6 9 17 4 12"/>
  </svg>`,
  fileDefault: `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
    <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
    <polyline points="14 2 14 8 20 8"/>
    <line x1="12" y1="18" x2="12" y2="12"/>
    <polyline points="9 15 12 12 15 15"/>
  </svg>`,
  fileOk: `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
    <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
    <polyline points="14 2 14 8 20 8"/>
    <polyline points="9 13 11 15 15 11"/>
  </svg>`,
  fileErr: `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
    <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
    <polyline points="14 2 14 8 20 8"/>
    <line x1="10" y1="13" x2="14" y2="17"/><line x1="14" y1="13" x2="10" y2="17"/>
  </svg>`,
};


/* ═══ INIT ══════════════════════════════════════════════════════════════════ */

async function loadSupportedSites() {
  try {
    const sites = await (await fetch(API.supportedSites)).json();
    supportedSitesEl.innerHTML = sites.map(s => `
      <button class="site-chip" data-url="${esc(s.example_url)}" title="Fill with ${esc(s.name)} example">
        <span class="chip-icon">${ICONS[s.icon] || ""}</span>${esc(s.name)}
      </button>`).join("");
    supportedSitesEl.querySelectorAll(".site-chip").forEach(chip => {
      chip.addEventListener("click", () => {
        jobsUrlInput.value = chip.dataset.url;
        jobsUrlInput.dispatchEvent(new Event("input"));
        jobsUrlInput.focus();
      });
    });
  } catch (e) { /* silent */ }
}

loadSupportedSites();


/* ═══ UPLOAD ════════════════════════════════════════════════════════════════ */

dropZone.addEventListener("click",    () => fileInput.click());
dropZone.addEventListener("dragover", e  => { e.preventDefault(); dropZone.classList.add("drag-over"); });
dropZone.addEventListener("dragleave",()  => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", e  => {
  e.preventDefault(); dropZone.classList.remove("drag-over");
  if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files[0]) handleFile(fileInput.files[0]); });

async function handleFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    setUploadState("error", `Only PDF supported (.${file.name.split(".").pop()})`);
    cvData = null; updateMatchBtn(); return;
  }
  setUploadState("loading", `Parsing ${file.name}…`);
  cardCV.classList.add("hidden");

  const fd = new FormData();
  fd.append("file", file);
  try {
    const resp = await fetch(API.parseCV, { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      setUploadState("error", data.error || "Failed to parse PDF");
      cvData = null;
    } else {
      cvData = data;
      setUploadState("ok", `${file.name} · parsed`);
      renderCV(data);
      cardCV.classList.remove("hidden");
    }
  } catch (e) {
    setUploadState("error", `Network error: ${e.message}`);
    cvData = null;
  }
  updateMatchBtn();
}

function setUploadState(state, msg) {
  dropZone.classList.remove("state-ok", "state-error", "state-loading", "drag-over");
  uploadFeedback.className = "upload-feedback";
  if (state === "ok") {
    dropZone.classList.add("state-ok");
    dropIcon.innerHTML = ICONS.fileOk;
    uploadFeedback.classList.add("feedback-ok");
    uploadFeedback.innerHTML = ICONS.check + `<span>${esc(msg)}</span>`;
  } else if (state === "error") {
    dropZone.classList.add("state-error");
    dropIcon.innerHTML = ICONS.fileErr;
    uploadFeedback.classList.add("feedback-err");
    uploadFeedback.innerHTML = ICONS.error + `<span>${esc(msg)}</span>`;
  } else {
    dropZone.classList.add("state-loading");
    dropIcon.innerHTML = ICONS.fileDefault;
    uploadFeedback.classList.add("feedback-spin");
    uploadFeedback.textContent = msg;
  }
  dropLabel.textContent = (state === "ok" || state === "loading")
    ? msg.split("·")[0].trim()
    : "Drop PDF here";
}


/* ═══ URL VALIDATION ════════════════════════════════════════════════════════ */

let urlTimer = null;
jobsUrlInput.addEventListener("input", () => {
  clearTimeout(urlTimer);
  const val = jobsUrlInput.value.trim();
  if (!val) { resetUrlState(); return; }
  urlTimer = setTimeout(() => doValidateUrl(val), 400);
});

async function doValidateUrl(url) {
  try {
    const resp = await fetch(API.validateUrl, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    applyUrlValidation(await resp.json());
  } catch (e) { resetUrlState(); }
}

function applyUrlValidation(data) {
  urlInputRow.className = "url-input-row";
  urlBadge.innerHTML = "";
  urlMsg.className = "url-validation-msg";
  urlMsg.textContent = "";

  if (!data.valid) {
    urlInputRow.classList.add("state-err");
    urlBadge.innerHTML = ICONS.error;
    urlMsg.classList.add("msg-err");
    urlMsg.textContent = data.error || "Invalid URL";
    urlValid = false; urlSupported = false;
  } else if (!data.supported) {
    urlInputRow.classList.add("state-unsupported");
    urlBadge.innerHTML = `<span style="font-size:1.15rem" title="Not supported">💀</span>`;
    urlMsg.classList.add("msg-unsupported");
    urlMsg.textContent = "This site is not yet supported";
    urlValid = true; urlSupported = false;
  } else {
    urlInputRow.classList.add("state-ok");
    urlBadge.innerHTML = ICONS[data.site.icon] || "";
    urlMsg.classList.add("msg-ok");
    urlMsg.textContent = `${data.site.name} · ready`;
    urlValid = true; urlSupported = true;
  }
  updateMatchBtn();
}

function resetUrlState() {
  urlInputRow.className = "url-input-row";
  urlBadge.innerHTML = "";
  urlMsg.className = "url-validation-msg";
  urlMsg.textContent = "";
  urlValid = false; urlSupported = false;
  updateMatchBtn();
}

function updateMatchBtn() {
  btnMatch.disabled = !(cvData && urlValid && urlSupported);
}


/* ═══ MATCH ═════════════════════════════════════════════════════════════════ */

btnMatch.addEventListener("click", async () => {
  const url = jobsUrlInput.value.trim();
  if (!url || !cvData) return;

  setMatchLoading(true);
  matchStatus.textContent = "Fetching & scoring jobs… may take 30–90 sec";
  matchStatus.className = "match-status";
  cardResults.classList.add("hidden");

  try {
    const resp = await fetch(API.match, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, cv_data: cvData }),
    });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      matchStatus.textContent = "✕ " + (data.error || "Unknown error");
      matchStatus.classList.add("is-error");
      return;
    }

    const modeLabel = data.scoring_mode === "ml_hybrid" ? "ML hybrid" : "heuristic";
    matchStatus.textContent =
      `Scanned ${data.total_scanned} positions · top ${data.jobs.length} · scored via ${modeLabel}`;

    renderResults(data.jobs, data.total_scanned, cvData);
    cardResults.classList.remove("hidden");
    setTimeout(() => cardResults.scrollIntoView({ behavior: "smooth", block: "nearest" }), 80);

  } catch (err) {
    matchStatus.textContent = "✕ " + err.message;
    matchStatus.classList.add("is-error");
  } finally {
    setMatchLoading(false);
  }
});

function setMatchLoading(on) {
  btnMatch.disabled = on;
  btnLabel.classList.toggle("hidden", on);
  btnSpinner.classList.toggle("hidden", !on);
}


/* ═══ CV RENDERER ═══════════════════════════════════════════════════════════ */

function renderCV(cv) {
  let html = `
    <div class="cv-name">${esc(cv.name)}</div>
    <div class="cv-contact">${esc(cv.contact)}</div>`;

  if (cv.summary) html += cvSec("Summary", `<p class="cv-summary">${esc(cv.summary)}</p>`);

  if (cv.tech_skills && Object.keys(cv.tech_skills).length) {
    const rows = Object.entries(cv.tech_skills).map(([cat, items]) => `
      <div class="skill-row">
        <span class="skill-cat">${esc(cat)}</span>
        <div class="tags">${items.map(t => `<span class="tag">${esc(t)}</span>`).join("")}</div>
      </div>`).join("");
    html += cvSec("Tech Skills", rows);
  }

  if (cv.experience && cv.experience.length) {
    const exps = cv.experience.map(job => {
      const bullets = job.description && job.description.length
        ? `<ul class="exp-bullets">${job.description.slice(0, 4).map(b => `<li>${esc(b)}</li>`).join("")}</ul>`
        : "";
      return `<div class="exp-item">
        <div class="exp-title">${esc(job.title)}</div>
        <div class="exp-period">${esc(job.period)}</div>${bullets}
      </div>`;
    }).join("");
    html += cvSec("Experience", exps);
  }

  if (cv.education && cv.education.length)
    html += cvSec("Education", cv.education.map(l => `<div class="cv-summary" style="margin-bottom:.25rem">${esc(l)}</div>`).join(""));

  if (cv.languages && cv.languages.length)
    html += cvSec("Languages", `<div class="tags">${cv.languages.map(l => `<span class="tag">${esc(l)}</span>`).join("")}</div>`);

  const bws = cv.buzzwords || [];
  html += `<div class="cv-section">
    <div class="kw-section-title">Keywords (${bws.length})</div>
    <div class="tags">
      ${bws.slice(0, 40).map(b => `<span class="kw-tag">${esc(b)}</span>`).join("")}
      ${bws.length > 40 ? `<span class="tag" style="color:var(--gray-400)">+${bws.length - 40} more</span>` : ""}
    </div>
  </div>`;
  cvPreview.innerHTML = html;
}

function cvSec(title, content) {
  return `<div class="cv-section"><div class="cv-section-title">${esc(title)}</div>${content}</div>`;
}


/* ═══ RESULTS RENDERER ══════════════════════════════════════════════════════ */

function renderResults(jobs, total, cv) {
  resultsCount.textContent = `· ${jobs.length} of ${total}`;
  const hasML = jobs.some(j => j.mode === "ml_hybrid");
  resultsMeta.textContent = hasML
    ? "Scored via ML hybrid (sentence embeddings + feature classifier)"
    : "Scored via heuristic (title + keywords + seniority)";

  resultsList.innerHTML = jobs.map((job, i) => buildCard(job, i, cv)).join("");

  // Attach feedback button listeners
  resultsList.querySelectorAll(".job-match-btn").forEach(btn => {
    btn.addEventListener("click", () => handleJobFeedback(btn));
  });
}

function buildCard(job, i, cv) {
  const bd      = job.score_breakdown || {};
  const kws     = (job.matched_keywords || []).slice(0, 10);
  const missing = (job.missing_keywords || []).slice(0, 8);
  const meta    = [job.company, job.location].filter(Boolean).map(esc).join(" · ");

  // Score colour
  const s = job.score;
  const scoreColor = s >= 68 ? "var(--green)" : s >= 42 ? "var(--orange)" : "#c62828";

  // Score breakdown bars
  const bars = Object.entries(bd).map(([label, pct]) =>
    bar(label, pct, pct >= 60 ? "bar-green" : pct >= 35 ? "bar-orange" : "bar-red")
  ).join("");

  // Source badge
  const modeBadge = job.source
    ? `<span class="mode-tag">${esc(job.source)}</span>` : "";

  // ── Experience badge ────────────────────────────────────────────────────────
  let expBadge = "";
  const exp = job.experience || null;
  if (exp && exp.cv_years !== undefined) {
    const cvYrs  = Number(exp.cv_years).toFixed(1);
    const reqMin = exp.required_min || 0;
    const label  = exp.match_label  || "unknown";
    const color  = label === "match"         ? "var(--green)"
                 : label === "overqualified" ? "var(--blue)"
                 : label === "unknown"       ? "var(--gray-400)"
                 : "#c62828";
    const reqText = reqMin > 0 ? `req ${reqMin}+ yrs` : "no req";
    expBadge = `<span class="exp-badge" style="color:${color}" title="${esc(label)}">⏱ ${cvYrs} yrs · ${reqText}</span>`;
  }

  // ── Location badge ──────────────────────────────────────────────────────────
  let locBadge = "";
  const locInfo = job.location_info || null;
  if (locInfo) {
    const lbl     = locInfo.match_label    || "unknown";
    const city    = (locInfo.parsed_city    || "").replace(/_/g, " ");
    const country = locInfo.parsed_country  || "";
    const isRemote= locInfo.remote;
    let locClass  = "loc-badge";
    let locText   = "";
    if (isRemote)               { locClass += " remote";       locText = "🌐 Remote"; }
    else if (lbl==="same_city")    { locClass += " same-city";    locText = `📍 ${city}`; }
    else if (lbl==="same_country") { locClass += " same-country"; locText = `🗺 ${country}`; }
    else if (lbl==="different_country") { locClass += " different"; locText = city || country || ""; }
    if (locText) locBadge = `<span class="${locClass}" title="${esc(lbl)}">${esc(locText)}</span>`;
  }

  // Encode for feedback buttons
  const featuresAttr = esc(JSON.stringify(job.raw_features || []));
  const metaAttr     = esc(JSON.stringify({
    job_title: job.title || "",
    job_url:   job.url   || "",
    cv_title:  cv ? (cv.title || cv.name || "") : "",
    score:     job.score,
  }));

  return `
  <div class="result-card" id="card-job-${i}" data-idx="${i}">
    <div class="result-rank">${String(i + 1).padStart(2, "0")}</div>

    <div class="result-top">
      <div class="score-pill" style="background:${scoreColor}">● ${job.score}%</div>
      ${modeBadge}
      ${expBadge}
      ${locBadge}
    </div>

    <div class="result-title">
      <a href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title)}</a>
    </div>
    ${meta ? `<div class="result-meta">${meta}</div>` : ""}

    <div class="score-bars">${bars}</div>

    ${kws.length ? `<div class="result-kws">${kws.map(k => `<span class="result-kw">${esc(k)}</span>`).join("")}</div>` : ""}

    ${missing.length ? `
    <div class="result-missing">
      <span class="missing-label">gaps:</span>
      ${missing.map(k => `<span class="result-kw result-kw-missing">${esc(k)}</span>`).join("")}
    </div>` : ""}

    <div class="card-actions">
      <button class="job-match-btn btn-job-match" data-label="1"
        data-features="${featuresAttr}" data-meta="${metaAttr}" data-card="card-job-${i}"
        title="Good match — train model">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
        Match!
      </button>
      <button class="job-match-btn btn-job-unmatch" data-label="0"
        data-features="${featuresAttr}" data-meta="${metaAttr}" data-card="card-job-${i}"
        title="Not a match — train model & remove">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
        Unmatch
      </button>
      <span class="feedback-inline" id="feedback-${i}"></span>
    </div>
  </div>`;
}


/* ═══ JOB FEEDBACK ══════════════════════════════════════════════════════════ */

async function handleJobFeedback(btn) {
  const label    = parseInt(btn.dataset.label);
  const cardId   = btn.dataset.card;
  const idx      = cardId.split("-").pop();
  const feedbackEl = document.getElementById(`feedback-${idx}`);
  const card       = document.getElementById(cardId);

  let features = [], meta = {};
  try { features = JSON.parse(btn.dataset.features || "[]"); } catch(e) {}
  try { meta     = JSON.parse(btn.dataset.meta     || "{}"); } catch(e) {}

  // Disable both buttons immediately
  card.querySelectorAll(".job-match-btn").forEach(b => b.disabled = true);

  if (label === 1) {
    // MATCH — highlight card, keep it, train
    card.classList.add("card-matched");
    feedbackEl.innerHTML = `<span class="fb-ok">✓ Matched · training…</span>`;
  } else {
    // UNMATCH — animate out, remove, train
    card.classList.add("card-unmatching");
    feedbackEl.innerHTML = `<span class="fb-remove">✕ Removed · training…</span>`;
  }

  // Call backend
  try {
    const resp = await fetch(API.jobFeedback, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label, raw_features: features, meta }),
    });
    const data = await resp.json();
    const t = data.training || {};

    if (label === 1) {
      feedbackEl.innerHTML = `<span class="fb-ok">✓ Matched${t.n_samples ? ` · ${t.n_samples} samples` : ""}${t.train_accuracy ? ` · acc ${t.train_accuracy}%` : ""}</span>`;
    } else {
      // Remove card after animation
      setTimeout(() => {
        card.style.maxHeight = card.offsetHeight + "px";
        card.offsetHeight; // force reflow
        card.style.maxHeight = "0";
        card.style.marginBottom = "0";
        card.style.overflow = "hidden";
        card.style.opacity  = "0";
        setTimeout(() => card.remove(), 350);
      }, 600);
    }
  } catch (e) {
    feedbackEl.innerHTML = `<span class="fb-err">network error</span>`;
    card.querySelectorAll(".job-match-btn").forEach(b => b.disabled = false);
    card.classList.remove("card-matched", "card-unmatching");
  }
}


/* ═══ SCORE BAR ═════════════════════════════════════════════════════════════ */

function bar(label, pct = 0, colorClass = "bar-orange") {
  return `<div class="bar-row">
    <span class="bar-label">${esc(label)}</span>
    <div class="bar-track"><div class="bar-fill ${colorClass}" style="width:${Math.min(pct,100)}%"></div></div>
    <span class="bar-pct">${pct}%</span>
  </div>`;
}


/* ═══ UTILS ═════════════════════════════════════════════════════════════════ */

function esc(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g,"&amp;").replace(/</g,"&lt;")
    .replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}
