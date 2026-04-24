"""
backend/cv_parser.py
══════════════════════════════════════════════════════════════════
CV PDF Parser — extracts structured blocks and clean buzzwords.

Key improvements over v1:
  - Buzzword extraction uses a tech-term whitelist + pattern matching
    instead of "all capitalized words" (which produced garbage like
    "javahttpsamazon.jobs", "u.si.e", domain names, URLs)
  - Multi-word tech phrases extracted: "CI/CD", "C++", "REST API",
    "end-to-end", "automated testing", etc.
  - Cleans bullet characters, HTML fragments, URLs before parsing
"""

import re
import pdfplumber

# ── Tech term signals — used to validate buzzword candidates ──────────────────

# Patterns that indicate a real tech term
_TECH_PATTERNS = [
    r"^[a-zA-Z][a-zA-Z0-9]*[+#]$",          # C++, C#, G++
    r"^[a-z][a-zA-Z0-9]{1,}$",               # pytest, pandas, redis
    r"^[A-Z][a-zA-Z0-9]{1,}$",               # Docker, Python, Kubernetes
    r"^[a-zA-Z]{2,}\.[a-zA-Z]{2,}$",         # node.js style (NOT domain.com)
    r"^[a-z]+[_\-][a-z]+$",                  # gitlab_ci, rest-api
    r"^\d+\.\d+$",                            # version numbers like 3.9
]

# Known tech terms — bypass all heuristics
_TECH_WHITELIST = {
    # Languages
    "python","java","kotlin","scala","rust","golang","go","swift","ruby",
    "javascript","typescript","php","bash","shell","perl","groovy","lua",
    "haskell","elixir","clojure","matlab","r","julia","c","c++","c#",
    # Frameworks / libs
    "pytorch","tensorflow","keras","flask","django","fastapi","spring",
    "rails","sinatra","react","vue","angular","svelte","express","nextjs",
    "selenium","playwright","cypress","pytest","junit","testng","rspec",
    "appium","xcuitest","espresso","detox","webdriverio","uiautomator",
    "opencv","pandas","numpy","scipy","requests","beautifulsoup",
    # CI/CD
    "jenkins","gitlab","github","bitbucket","circleci","travis","teamcity",
    "ansible","terraform","puppet","chef","helm","argocd","fluxcd",
    "docker","kubernetes","k8s","podman","containerd","rancher","openshift",
    "allure","reportportal","sonarqube",
    # Cloud
    "aws","gcp","azure","lambda","s3","ec2","rds","dynamodb","bigquery",
    # DBs
    "postgresql","mysql","sqlite","mongodb","redis","cassandra","kafka",
    "rabbitmq","elasticsearch","neo4j","clickhouse","snowflake","databricks",
    # Protocols
    "rest","graphql","grpc","websocket","mqtt","http","https","tcp","tls",
    "ssh","ftp","smtp","dns","oauth","jwt","json","xml","yaml","protobuf",
    # Testing terms
    "tdd","bdd","e2e","unit","integration","smoke","regression","load",
    "performance","chaos","contract","mutation","acceptance",
    # Tools
    "git","jira","confluence","postman","swagger","openapi","figma",
    "vim","intellij","pycharm","vscode","xcode","adb","logcat",
    # DevOps
    "linux","bash","zsh","grep","curl","nginx","apache","vault","consul",
    "prometheus","grafana","kibana","logstash","splunk","datadog",
    # Embedded/auto
    "canbus","dbus","uds","modbus","embedded","firmware","ros","rtos",
    "autosar","vhdl","verilog",
    # ML
    "bert","gpt","transformer","llm","mlflow","kubeflow","airflow",
    "xgboost","lightgbm","svm","lstm","cnn",
    # Methodologies
    "scrum","kanban","agile","sre","devops","gitops","mlops",
    "microservices","serverless","ci","cd","cicd",
    # Multi-word handled separately below
}

# Multi-word tech phrases to extract as single tokens
_TECH_PHRASES = [
    "ci/cd", "rest api", "rest apis", "graphql api",
    "c++", "c#", "node.js", "vue.js", "react.js",
    "end-to-end", "e2e testing", "end to end",
    "automated testing", "test automation", "test framework",
    "unit testing", "integration testing", "load testing",
    "performance testing", "regression testing", "smoke testing",
    "api testing", "ui testing", "mobile testing",
    "docker compose", "github actions", "gitlab ci",
    "machine learning", "deep learning", "natural language processing",
    "continuous integration", "continuous deployment", "continuous delivery",
    "test driven development", "behavior driven development",
    "version control", "code review", "pair programming",
    "object oriented", "functional programming",
    "microservice", "event driven", "message queue",
]

# Hard blacklist — tokens that look tech but are noise
_BLACKLIST = {
    # URLs and domains
    "amazon.jobs","amazon.com","apple.com","linkedin.com","github.com",
    "stackoverflow.com","google.com","http","https","www",
    # Generic words
    "the","and","for","are","with","you","our","will","have","that",
    "this","from","your","must","etc","can","may","such","not","but",
    "experience","experiences","work","working","team","teams",
    "strong","excellent","great","good","well","high","large","multiple",
    "various","different","new","old","current","previous","next",
    "year","years","month","months","day","days","time","times",
    "project","projects","product","products","service","services",
    "ability","skill","skills","knowledge","understanding",
    "company","organization","business","office","department",
    "role","position","candidate","opportunity","responsibility",
    "lab126","u.si.e",  # specific noise seen in real data
    # Single chars and very short non-tech
    "a","i","an","in","on","at","by","of","to","up","be","do","go",
    "is","it","as","we","he","she","or","if","so","my","no","us","me",
}


# ── Section detection ─────────────────────────────────────────────────────────

SECTION_PATTERNS = {
    "summary":    [r"^(summary|profile|about me|objective|professional summary)"],
    "tech_skills":[r"^(tech(nical)?\s*skills?|skills?|technologies|tools|stack|competencies)"],
    "experience": [r"^(experience|employment|work history|work experience|professional experience|career)"],
    "education":  [r"^(education|training|certifications?|academic|qualifications?|courses?)"],
    "languages":  [r"^(languages?)"],
    "other_skills":[r"^(others?|additional|tools & technologies|more skills)"],
}


def _detect_section(line: str) -> str | None:
    clean = line.strip().lower()
    if not clean or len(clean) > 60:
        return None
    for key, patterns in SECTION_PATTERNS.items():
        for pat in patterns:
            if re.match(pat, clean, re.IGNORECASE):
                return key
    return None


def _clean_line(line: str) -> str:
    """Remove PDF artifacts, URLs, bullet noise."""
    # Remove URLs
    line = re.sub(r"https?://\S+", " ", line)
    # Remove email-like tokens
    line = re.sub(r"\S+@\S+\.\S+", " ", line)
    # Normalize bullet chars
    line = re.sub(r"^[\•\·\‣\▪\▸\◦\–\—\*\-]\s*", "", line.strip())
    # Remove HTML entities
    line = re.sub(r"&[a-z]+;", " ", line)
    # Collapse whitespace
    line = re.sub(r"\s{2,}", " ", line)
    return line.strip()


# ── Buzzword extraction — the important part ──────────────────────────────────

def _is_tech_token(token: str) -> bool:
    """Return True if token looks like a genuine tech term."""
    t = token.strip().lower()
    if not t or len(t) < 2:
        return False
    # Hard blacklist
    if t in _BLACKLIST:
        return False
    # Skip if looks like a URL fragment (contains dot + extension pattern)
    if re.search(r"\.(com|org|net|io|jobs|html|php|py|js)$", t):
        return False
    # Skip pure numbers
    if re.match(r"^\d+$", t):
        return False
    # Skip if contains path separators or looks like a URL path
    if "/" in t and not any(x in t for x in ["ci/cd", "c++", "node.js", "vue.js"]):
        return False
    # In whitelist → yes
    if t in _TECH_WHITELIST:
        return True
    # Matches tech pattern → yes
    for pat in _TECH_PATTERNS:
        if re.match(pat, token):
            return True
    return False


def _extract_phrases(text: str) -> list[str]:
    """Extract known multi-word tech phrases from text."""
    found = []
    text_lower = text.lower()
    for phrase in _TECH_PHRASES:
        if phrase in text_lower:
            # Normalize: use the phrase itself
            found.append(phrase.replace(" ", "_").replace("/", "_"))
    return found


def _extract_buzzwords(tech_categories: dict, experience: list[dict],
                       summary: str = "", other_skills: list[str] = None) -> list[str]:
    """
    Extract clean tech buzzwords from CV.

    Sources (in priority order):
      1. Tech Skills section (most reliable — user explicitly listed)
      2. Multi-word phrases from all sections
      3. Validated tokens from experience bullets
      4. Summary section tech terms
    """
    words: set[str] = set()

    # ── Source 1: Tech Skills section ────────────────────────────────────────
    for items in tech_categories.values():
        for item in items:
            # Split by common delimiters
            parts = re.split(r"[,;/\s]+", item)
            for p in parts:
                p = p.strip().strip("•·()[]{}\"'")
                if p and _is_tech_token(p):
                    words.add(p.lower())

    # ── Source 2: Multi-word phrases from all sections ────────────────────────
    all_text = summary + " " + " ".join(
        " ".join(j.get("description", [])) for j in experience
    )
    if other_skills:
        all_text += " " + " ".join(other_skills)
    words.update(_extract_phrases(all_text))

    # ── Source 3: Validated tokens from experience bullets ────────────────────
    for job in experience:
        for line in job.get("description", []):
            cleaned = _clean_line(line)
            # Extract capitalized tokens (likely proper nouns = tech names)
            for token in re.findall(r"\b[A-Z][a-zA-Z0-9+#.]{1,}\b", cleaned):
                if _is_tech_token(token):
                    words.add(token.lower())
            # Extract tokens that look like versions: Python3, Node18, k8s
            for token in re.findall(r"\b[a-zA-Z]{2,}[\d.]+\b", cleaned):
                if len(token) <= 12 and _is_tech_token(token):
                    words.add(token.lower())

    # ── Source 4: Summary section ─────────────────────────────────────────────
    for token in re.findall(r"\b[A-Z][a-zA-Z0-9+#.]{1,}\b", summary):
        if _is_tech_token(token):
            words.add(token.lower())

    # Final cleanup: remove anything still in blacklist or too short
    words = {w for w in words if w not in _BLACKLIST and len(w) >= 2}

    return sorted(words)


# ── Main parser ───────────────────────────────────────────────────────────────

def parse_cv_pdf(pdf_path: str) -> dict:
    """Parse a CV PDF and return structured data."""
    raw_lines = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text(x_tolerance=2, y_tolerance=2)
            if text:
                raw_lines.extend(text.splitlines())

    # --- Header: name & contact ---
    name = ""
    contact = ""
    header_end = 0
    for i, line in enumerate(raw_lines[:8]):
        stripped = line.strip()
        if not stripped:
            continue
        if not name and len(stripped) > 2 and not any(c in stripped for c in ["@", "+", "|", "http"]):
            name = stripped
            header_end = i + 1
        elif not contact and ("|" in stripped or "@" in stripped or "+" in stripped):
            contact = stripped
            header_end = i + 1

    # --- Section segmentation ---
    sections: dict[str, list[str]] = {
        "summary": [], "tech_skills": [], "experience": [],
        "education": [], "languages": [], "other_skills": [], "other": [],
    }
    current_section = "other"

    for line in raw_lines[header_end:]:
        detected = _detect_section(line)
        if detected:
            current_section = detected
            continue
        sections[current_section].append(line)

    def clean_block(lines):
        return [_clean_line(l) for l in lines if _clean_line(l)]

    # --- Tech skills ---
    tech_raw = clean_block(sections["tech_skills"] + sections["other_skills"])
    tech_categories: dict[str, list[str]] = {}
    for line in tech_raw:
        # Handle "Category: item1, item2" format
        if ":" in line:
            # Remove leading bullet
            line = re.sub(r"^[•·\-\*]\s*", "", line)
            key, _, val = line.partition(":")
            key = key.strip().lstrip("•·-* ")
            items = [v.strip() for v in re.split(r"[,;]", val) if v.strip()]
            if key and items:
                tech_categories[key] = items
                continue
        # Bare comma-separated list
        items = [v.strip() for v in re.split(r"[,;]", line) if v.strip()]
        if len(items) > 1:
            tech_categories.setdefault("Other", []).extend(items)

    # --- Experience ---
    exp_raw = clean_block(sections["experience"])
    experience = _parse_experience(exp_raw)

    # --- Summary ---
    summary_text = " ".join(clean_block(sections["summary"]))

    # --- Buzzwords ---
    buzzwords = _extract_buzzwords(
        tech_categories, experience,
        summary=summary_text,
        other_skills=clean_block(sections["other_skills"]),
    )

    # Parse CV location from contact line
    from ml.model.experience import parse_location as _parse_loc
    cv_location = _parse_loc(contact + " " + " ".join(raw_lines[:4]))

    return {
        "name":       name,
        "contact":    contact,
        "summary":    summary_text,
        "tech_skills":tech_categories,
        "experience": experience,
        "education":  clean_block(sections["education"]),
        "languages":  clean_block(sections["languages"]),
        "buzzwords":  buzzwords,
        "title":      _infer_title(name, raw_lines[:6]),
        "location":   cv_location,
    }


def _parse_experience(lines: list[str]) -> list[dict]:
    """Split experience block into individual jobs."""
    jobs = []
    current = None
    date_pattern = re.compile(
        r"\b(\d{2}\.\d{4}|\d{4})\s*[-–—]\s*(\d{2}\.\d{4}|\d{4}|present|current)\b",
        re.IGNORECASE,
    )
    for line in lines:
        if date_pattern.search(line):
            if current:
                jobs.append(current)
            dm = date_pattern.search(line)
            title_part = line[:dm.start()].strip() if dm else line
            current = {"title": title_part, "period": dm.group(0) if dm else "", "description": []}
        elif current is not None:
            stripped = line.strip()
            if stripped:
                current["description"].append(stripped)
    if current:
        jobs.append(current)
    return jobs


def _infer_title(name: str, top_lines: list[str]) -> str:
    for line in top_lines:
        s = line.strip()
        if s and s != name and len(s) < 100:
            if any(kw in s.lower() for kw in [
                "engineer","developer","qa","sdet","lead","architect",
                "analyst","manager","scientist","devops","specialist"
            ]):
                return s
    return name
