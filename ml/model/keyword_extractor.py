"""
ml/model/keyword_extractor.py
══════════════════════════════════════════════════════════════════
Smart keyword extraction with multi-layer filtering.

Problem being solved:
  Raw tokenisation of job text yields noise like:
  "experience", "test", "mbition", "systems", "working", "apply",
  "automotive", "work", "cases", "chance", "create", "don", "facing"

  These are either:
    A) Generic English words (not tech skills)
    B) Company/brand names
    C) Job-ad boilerplate ("apply", "chance", "future")
    D) Too-short or too-common tokens

Solution — 4 filter layers:
  1. Extended stopword list  (generic + HR-boilerplate + company names)
  2. POS-like heuristic      (skip pure verbs/adj that aren't tech terms)
  3. TF-IDF importance score (prefer words rare in general text but
                              frequent in this job posting)
  4. Tech-signal whitelist   (reward words that look like tech terms:
                              CamelCase, contain digits, contain +/#/.,
                              or appear in known-tech vocabulary)

Output: ranked list of (word, score, category) where category is
  "tech"    — clearly a technology / tool / language
  "skill"   — soft/domain skill explicitly required
  "keyword" — important job-specific term worth noting

Used by:
  scorer.py   → missing_keywords()
  routes.py   → matched_keywords highlight
"""

from __future__ import annotations

import re
import math
from collections import Counter
from typing import NamedTuple

# ══════════════════════════════════════════════════════════════════════════════
#  STOPWORD LAYERS
# ══════════════════════════════════════════════════════════════════════════════

# Layer 1a: Standard English stopwords
_EN_STOP = {
    "the","and","for","are","with","you","our","will","have","that",
    "this","from","your","must","etc","can","may","such","not","but",
    "has","its","able","they","their","also","more","been","than","some",
    "into","over","which","when","what","where","who","how","all","any",
    "each","both","being","those","after","before","through","during",
    "about","against","between","under","above","should","would","could",
    "were","was","had","his","her","him","she","him","they","them","we",
    "use","used","using","make","made","work","works","working","new",
    "need","needs","needed","help","helps","helping","build","builds",
    "building","good","well","high","low","large","small","big","long",
    "short","full","open","close","see","set","get","got","let","put",
    "take","made","give","show","find","come","comes","go","goes",
    "want","like","know","think","look","say","said","tell","ask",
}

# Layer 1b: HR / job-ad boilerplate — these appear in almost every posting
_HR_BOILERPLATE = {
    # Actions in job ads
    "apply","applying","application","applications","candidate","candidates",
    "opportunity","opportunities","join","joining","hiring","hire","hired",
    "role","roles","position","positions","opening","openings","vacancy",
    "responsibilities","responsibility","requirement","requirements",
    "qualifications","qualification","experience","experiences","experienced",
    "preferred","required","desired","beneficial","plus","bonus","ideally",
    # Generic work words that aren't skills
    "team","teams","teamwork","colleague","colleagues","member","members",
    "company","companies","organization","organisation","business","businesses",
    "employee","employees","employer","department","departments",
    "mission","vision","value","values","culture","environment",
    "office","offices","workplace","location","locations","site","sites",
    "remote","hybrid","onsite","relocation","visa","sponsorship",
    # Time/process words
    "daily","weekly","monthly","annual","annually","regular","regularly",
    "ongoing","continuous","continuously","frequent","frequently",
    "deadline","deadlines","timeline","timelines","schedule","schedules",
    "project","projects","product","products","service","services",
    "deliverable","deliverables","milestone","milestones",
    # Generic adjectives
    "strong","excellent","great","outstanding","exceptional","proven",
    "solid","robust","comprehensive","extensive","broad","deep","rich",
    "effective","efficient","innovative","creative","proactive","dynamic",
    "flexible","agile","fast","quickly","rapidly","independently",
    "passionate","motivated","driven","enthusiastic","detail","oriented",
    "relevant","related","similar","equivalent","comparable",
    "various","diverse","multiple","several","different","range",
    # Generic nouns that aren't skills
    "ability","abilities","skill","skills","knowledge","understanding",
    "approach","approaches","solution","solutions","problem","problems",
    "challenge","challenges","issue","issues","task","tasks",
    "process","processes","practice","practices","method","methods",
    "area","areas","field","fields","domain","domains",
    "impact","results","result","outcome","outcomes","success","successful",
    "growth","improvement","improvements","benefit","benefits",
    "focus","focused","ownership","responsibility","accountability",
    "communication","communications","collaboration","collaborative",
    "documentation","doc","docs","written","verbal","presentation",
    "degree","bachelor","master","phd","university","college","academic",
    "year","years","month","months","day","days","time","times",
    # Filler
    "please","thank","thanks","welcome","invite","would","like","love",
    "chance","future","create","don","facing","cases","infotainment",
    "systems","working","apply","development","software","automotive",
    "work","case","world","global","local","national","international",
    "including","includes","included","include","also","even","still",
    "already","always","often","sometimes","never","ever","just","only",
    "especially","particularly","specifically","primarily","mainly",
    "provide","providing","provided","provides","ensure","ensuring",
    "ensures","support","supporting","supports","maintain","maintaining",
    "maintains","improve","improving","improves","develop","developing",
    "develops","manage","managing","manages","lead","leading","leads",
    "drive","driving","drives","deliver","delivering","delivers",
    "implement","implementing","implements","design","designing","designs",
    "create","creating","creates","define","defining","defines",
    "identify","identifying","identifies","analyse","analyzing","analyze",
    "review","reviewing","reviews","monitor","monitoring","monitors",
    "test","testing","tests","debug","debugging","debugs","fix","fixing",
    "write","writing","writes","read","reading","reads","learn","learning",
}

# Layer 1c: Company/brand names that should not appear as "missing skills"
_BRAND_NOISE = {
    "mbition","mercedes","benz","apple","amazon","google","microsoft",
    "linkedin","facebook","meta","netflix","spotify","airbnb","uber",
    "lyft","twitter","oracle","ibm","sap","vmware","cisco","intel",
    "nvidia","amd","arm","qualcomm","broadcom","hp","dell","lenovo",
    "samsung","lg","sony","philips","bosch","siemens","bmw","audi",
    "volkswagen","porsche","tesla","ford","gm","toyota","honda",
}

# Combined master stoplist
_ALL_STOP = _EN_STOP | _HR_BOILERPLATE | _BRAND_NOISE


# ══════════════════════════════════════════════════════════════════════════════
#  TECH TERM SIGNALS
# ══════════════════════════════════════════════════════════════════════════════

# Known tech vocabulary — these get a score boost
_TECH_VOCAB: set[str] = {
    # Languages
    "python","java","kotlin","scala","rust","golang","go","swift","ruby",
    "javascript","typescript","php","cpp","csharp","bash","shell","perl",
    "matlab","r","julia","haskell","elixir","clojure","groovy","lua",
    # Frameworks / libs
    "pytorch","tensorflow","keras","sklearn","pandas","numpy","scipy",
    "flask","django","fastapi","spring","hibernate","rails","sinatra",
    "react","vue","angular","svelte","nextjs","nuxt","gatsby","express",
    "selenium","playwright","cypress","pytest","junit","testng","rspec",
    "appium","xcuitest","espresso","detox","webdriver","uiautomator",
    # CI/CD / DevOps
    "jenkins","gitlab","github","bitbucket","circleci","travis","teamcity",
    "ansible","terraform","puppet","chef","helm","argocd","fluxcd",
    "docker","kubernetes","k8s","podman","containerd","rancher","openshift",
    "prometheus","grafana","kibana","elasticsearch","logstash","splunk",
    "datadog","newrelic","pagerduty","sentry","jaeger","zipkin",
    # Cloud
    "aws","gcp","azure","lambda","s3","ec2","rds","dynamodb","cloudformation",
    "bigquery","cloudstorage","functions","appengine","gke","eks","aks",
    # Databases
    "postgresql","mysql","sqlite","mongodb","redis","cassandra","kafka",
    "rabbitmq","elasticsearch","neo4j","clickhouse","snowflake","databricks",
    "dynamodb","couchdb","mariadb","oracle","mssql",
    # Protocols / networking
    "rest","graphql","grpc","websocket","mqtt","amqp","http","https","tcp",
    "udp","tls","ssl","ssh","ftp","smtp","dns","ldap","oauth","jwt","openid",
    "json","xml","yaml","protobuf","avro","parquet","csv",
    # Testing domains
    "unittest","integration","e2e","regression","smoke","sanity","load",
    "performance","chaos","contract","mutation","acceptance","bdd","tdd",
    "coverage","allure","reportportal","sonarqube","codecov",
    # Tools
    "git","svn","jira","confluence","notion","slack","postman","insomnia",
    "swagger","openapi","storybook","figma","xcode","android","studio",
    "vscode","intellij","pycharm","vim","neovim","emacs","tmux",
    # Embedded / automotive
    "canbus","dbus","uds","modbus","lin","flexray","autosar","ros",
    "rtos","freertos","zephyr","embedded","firmware","fpga","vhdl","verilog",
    # ML/AI
    "bert","gpt","transformer","llm","rag","embedding","finetuning",
    "langchain","huggingface","mlflow","kubeflow","airflow","spark","flink",
    "xgboost","lightgbm","catboost","svm","knn","lstm","cnn","gan",
    # Methodologies
    "scrum","kanban","xp","sre","devsecops","devops","gitops","mlops",
    "microservices","monolith","serverless","event-driven","cqrs","ddd",
    "solid","dry","kiss","clean","hexagonal","cdc","soa",
    # Specific tech terms
    "opencv","allure","selenium","pytest","docker","kubernetes","gitlab",
    "jenkins","github","terraform","helm","argo","flux","vault","consul",
    "nginx","apache","haproxy","traefik","istio","envoy","linkerd",
}

# ══════════════════════════════════════════════════════════════════════════════
#  SCORING
# ══════════════════════════════════════════════════════════════════════════════

class Keyword(NamedTuple):
    word:     str
    score:    float      # 0–1, higher = more important
    category: str        # "tech" | "skill" | "keyword"
    freq:     int        # occurrences in job text


def _is_tech_signal(word: str) -> bool:
    """Heuristic: does this word look like a technology term?"""
    w = word.lower()

    # In known vocab
    if w in _TECH_VOCAB:
        return True

    # Has a version number pattern: python3, node18, k8s, es7
    if re.search(r"\d", w) and len(w) >= 3:
        return True

    # Contains tech punctuation
    if any(c in word for c in ("+", "#", ".")):
        return True

    # CamelCase (not at start of sentence — already lowercased)
    if re.search(r"[A-Z][a-z]+[A-Z]", word):
        return True

    # Looks like an acronym (2-6 uppercase letters)
    if re.match(r"^[A-Z]{2,6}$", word):
        return True

    return False


def _tf_idf_importance(word: str, job_text: str, word_freq: Counter) -> float:
    """
    Pseudo-TF-IDF using:
      TF  = normalised frequency in this job description
      IDF = log(1 / estimated_doc_freq) using a rough corpus prior

    We don't have a real corpus, so we use a proxy:
    - Words in _TECH_VOCAB get high IDF (rare in general text)
    - Words in _ALL_STOP get IDF = 0 (common everywhere)
    - Others: IDF proportional to word length and digit presence
    """
    tf = word_freq[word] / max(len(word_freq), 1)

    w = word.lower()
    if w in _ALL_STOP:
        return 0.0
    if w in _TECH_VOCAB:
        idf = 3.0         # very discriminative
    elif any(c.isdigit() for c in w) and len(w) >= 3:
        idf = 2.5         # version numbers, model names
    elif len(w) >= 8:
        idf = 1.8         # long words are rarer
    elif len(w) >= 5:
        idf = 1.2
    else:
        idf = 0.6

    return tf * idf


# ══════════════════════════════════════════════════════════════════════════════
#  PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════

def extract_job_keywords(job_text: str, top_n: int = 40) -> list[Keyword]:
    """
    Extract the most meaningful keywords from a job description.
    Returns ranked list of Keyword(word, score, category, freq).
    """
    text_lower = re.sub(r"<[^>]+>", " ", job_text).lower()

    # Tokenise: keep alphanumeric + special tech chars
    raw_tokens = re.findall(r"\b[\w+#.]{2,}\b", text_lower)

    # Count frequencies
    freq = Counter(t for t in raw_tokens if t not in _ALL_STOP and len(t) >= 2)

    scored: list[Keyword] = []
    seen: set[str] = set()

    for word, count in freq.items():
        if word in seen:
            continue
        seen.add(word)

        # Hard filter: stopwords
        if word in _ALL_STOP:
            continue

        # Hard filter: purely numeric or single-char
        if re.match(r"^\d+$", word) or len(word) < 2:
            continue

        # Compute importance
        importance = _tf_idf_importance(word, text_lower, freq)

        if importance <= 0:
            continue

        # Categorise
        if word in _TECH_VOCAB or _is_tech_signal(word):
            category = "tech"
            importance *= 1.4   # boost tech terms
        elif count >= 2:
            category = "skill"
            importance *= 1.1
        else:
            category = "keyword"

        scored.append(Keyword(word=word, score=importance, category=category, freq=count))

    # Sort: tech first, then by score
    scored.sort(key=lambda k: (-{"tech": 2, "skill": 1, "keyword": 0}[k.category], -k.score))
    return scored[:top_n]


def missing_keywords_smart(
    cv_data: dict,
    job: dict,
    top_n: int = 20,
) -> list[dict]:
    """
    Return job keywords absent from CV, with quality filtering.

    Returns list of {word, score, category, freq} sorted by importance.
    Only includes words that are genuinely skills/tech — not boilerplate.
    """
    job_text = f"{job.get('title', '')} {job.get('description', '')}"
    cv_kw    = set(cv_data.get("buzzwords", []))

    # Also check CV full text for partial matches
    cv_text  = " ".join([
        cv_data.get("summary", ""),
        " ".join(cv_data.get("buzzwords", [])),
        " ".join(
            item
            for items in cv_data.get("tech_skills", {}).values()
            for item in items
        ),
        " ".join(
            f"{j.get('title', '')} {' '.join(j.get('description', []))}"
            for j in cv_data.get("experience", [])
        ),
    ]).lower()

    all_kw = extract_job_keywords(job_text, top_n=60)

    missing = []
    for kw in all_kw:
        w = kw.word.lower()
        # Skip if in CV buzzwords
        if w in cv_kw:
            continue
        # Skip if word appears anywhere in CV text (partial match)
        if re.search(rf"\b{re.escape(w)}\b", cv_text):
            continue
        # Only include tech + skill categories (drop generic "keywords")
        if kw.category == "keyword" and kw.freq < 2:
            continue
        missing.append({
            "word":     kw.word,
            "score":    round(kw.score, 3),
            "category": kw.category,
            "freq":     kw.freq,
        })
        if len(missing) >= top_n:
            break

    return missing


def matched_keywords_smart(
    cv_data: dict,
    job: dict,
) -> list[dict]:
    """
    Return CV keywords that appear in the job — but only meaningful ones.
    """
    job_text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    cv_kw    = set(cv_data.get("buzzwords", []))

    # Score each matched keyword by its TF-IDF importance in job
    job_kw_scored = {kw.word: kw for kw in extract_job_keywords(job_text, top_n=60)}

    matched = []
    for w in cv_kw:
        if re.search(rf"\b{re.escape(w)}\b", job_text):
            info = job_kw_scored.get(w)
            matched.append({
                "word":     w,
                "score":    info.score if info else 0.5,
                "category": info.category if info else "keyword",
                "freq":     info.freq if info else job_text.count(w),
            })

    # Sort: tech first, then by score
    matched.sort(key=lambda k: (-{"tech": 2, "skill": 1, "keyword": 0}.get(k["category"], 0), -k["score"]))
    return matched
