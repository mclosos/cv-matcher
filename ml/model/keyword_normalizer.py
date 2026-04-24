"""
ml/model/keyword_normalizer.py
══════════════════════════════════════════════════════════════════
Normalizes tech keywords so that:
  "REST", "REST API", "RESTful API", "RESTful"  → "rest_api"
  "CI/CD", "CI CD", "Continuous Integration"     → "ci_cd"
  "JavaScript", "JS", "javascript"               → "javascript"
  "PostgreSQL", "Postgres", "postgres"            → "postgresql"
  "K8s", "Kubernetes"                            → "kubernetes"
  "ML", "Machine Learning"                       → "machine_learning"

Also extracts structured keyword data from job/CV text:
  - programming languages
  - frameworks/libraries
  - tools/platforms
  - methodologies
  - soft skills (if relevant)
"""

from __future__ import annotations
import re
from functools import lru_cache

# ── Canonical forms ───────────────────────────────────────────────────────────
# Map of alias → canonical name
# Order matters: longer phrases first to avoid partial matches

ALIASES: dict[str, str] = {
    # REST variants
    "restful api":           "rest_api",
    "restful apis":          "rest_api",
    "rest apis":             "rest_api",
    "rest api":              "rest_api",
    "rest services":         "rest_api",
    "restful":               "rest_api",
    "rest":                  "rest_api",

    # GraphQL
    "graphql api":           "graphql",
    "graph ql":              "graphql",

    # gRPC
    "grpc apis":             "grpc",
    "grpc api":              "grpc",

    # CI/CD
    "continuous integration/continuous deployment": "ci_cd",
    "continuous integration/continuous delivery":   "ci_cd",
    "continuous integration and deployment":        "ci_cd",
    "continuous integration":                       "ci_cd",
    "continuous delivery":                          "ci_cd",
    "continuous deployment":                        "ci_cd",
    "ci/cd":                                        "ci_cd",
    "ci / cd":                                      "ci_cd",
    "ci cd":                                        "ci_cd",

    # Kubernetes
    "kubernetes":            "kubernetes",
    "k8s":                   "kubernetes",

    # Docker
    "docker compose":        "docker_compose",
    "docker-compose":        "docker_compose",

    # JavaScript
    "javascript":            "javascript",
    "java script":           "javascript",

    # TypeScript
    "typescript":            "typescript",
    "type script":           "typescript",

    # Python
    "python3":               "python",
    "python 3":              "python",
    "python2":               "python",

    # C++ / C# (keep as-is, just normalize case)
    "c++":                   "cpp",
    "c plus plus":           "cpp",
    "c#":                    "csharp",
    "c sharp":               "csharp",

    # Go / Golang
    "golang":                "go",
    "go lang":               "go",

    # Node.js
    "node.js":               "nodejs",
    "node js":               "nodejs",
    "nodejs":                "nodejs",

    # React
    "react.js":              "react",
    "reactjs":               "react",
    "react js":              "react",

    # Vue
    "vue.js":                "vue",
    "vuejs":                 "vue",
    "vue js":                "vue",

    # Angular
    "angular.js":            "angular",
    "angularjs":             "angular",

    # Databases
    "postgresql":            "postgresql",
    "postgres":              "postgresql",
    "mysql":                 "mysql",
    "mongo db":              "mongodb",
    "elastic search":        "elasticsearch",

    # Machine Learning
    "machine learning":      "machine_learning",
    "machine-learning":      "machine_learning",

    # Deep Learning
    "deep learning":         "deep_learning",
    "deep-learning":         "deep_learning",

    # Test automation
    "test automation":       "test_automation",
    "automated testing":     "test_automation",
    "test automatization":   "test_automation",
    "automation testing":    "test_automation",

    # End-to-end
    "end-to-end testing":    "e2e_testing",
    "end to end testing":    "e2e_testing",
    "e2e testing":           "e2e_testing",
    "e2e tests":             "e2e_testing",
    "end-to-end tests":      "e2e_testing",

    # Unit testing
    "unit testing":          "unit_testing",
    "unit tests":            "unit_testing",

    # Integration testing
    "integration testing":   "integration_testing",
    "integration tests":     "integration_testing",

    # API testing
    "api testing":           "api_testing",
    "api tests":             "api_testing",

    # Performance testing
    "performance testing":   "performance_testing",
    "load testing":          "load_testing",
    "stress testing":        "stress_testing",

    # TDD / BDD
    "test driven development": "tdd",
    "test-driven development": "tdd",
    "behaviour driven development": "bdd",
    "behavior driven development":  "bdd",
    "behaviour-driven development": "bdd",
    "behavior-driven development":  "bdd",

    # DevOps
    "dev ops":               "devops",
    "dev-ops":               "devops",

    # GitOps
    "git ops":               "gitops",
    "git-ops":               "gitops",

    # Cloud
    "amazon web services":   "aws",
    "google cloud platform": "gcp",
    "google cloud":          "gcp",
    "microsoft azure":       "azure",

    # Version control
    "version control":       "git",
    "git version control":   "git",

    # Object-oriented
    "object oriented programming": "oop",
    "object-oriented programming": "oop",
    "object oriented":       "oop",
    "object-oriented":       "oop",

    # Microservices
    "micro services":        "microservices",
    "micro-services":        "microservices",

    # Agile
    "agile methodology":     "agile",
    "agile methodologies":   "agile",

    # Linux
    "linux os":              "linux",
    "unix":                  "linux",
    "unix/linux":            "linux",

    # QA
    "quality assurance":     "qa",
    "quality engineering":   "qa",

    # CI tools
    "github actions":        "github_actions",
    "gitlab ci":             "gitlab_ci",
    "gitlab ci/cd":          "gitlab_ci",
    "jenkins ci":            "jenkins",

    # Testing frameworks
    "pytest":                "pytest",
    "py.test":               "pytest",
    "junit 5":               "junit",
    "junit5":                "junit",
}

# Sort aliases by length descending — match longer phrases first
_SORTED_ALIASES = sorted(ALIASES.items(), key=lambda x: -len(x[0]))


def normalize(term: str) -> str:
    """
    Normalize a single keyword to its canonical form.
    Returns the canonical name (snake_case) or the lowercased input.
    """
    t = term.strip().lower()
    # Direct alias lookup
    if t in ALIASES:
        return ALIASES[t]
    # Already canonical (snake_case)
    return re.sub(r"[^a-z0-9_+#]", "_", t).strip("_")


def normalize_set(terms: list[str]) -> set[str]:
    """Normalize a list of terms to a canonical set."""
    result = set()
    for t in terms:
        canonical = normalize(t)
        if canonical:
            result.add(canonical)
    return result


def extract_all_phrases(text: str) -> set[str]:
    """
    Scan text for all known alias phrases and return canonical forms.
    Used to enrich keyword sets from free text.
    """
    found: set[str] = set()
    text_lower = text.lower()

    for alias, canonical in _SORTED_ALIASES:
        if alias in text_lower:
            found.add(canonical)

    return found


def compare_keyword_sets(cv_kw: set[str], job_kw: set[str]) -> dict:
    """
    Compare two normalized keyword sets.
    Returns {matched, missing, coverage, overlap_ratio}
    """
    # Normalize both
    cv_norm  = normalize_set(list(cv_kw))
    job_norm = normalize_set(list(job_kw))

    matched  = cv_norm & job_norm
    missing  = job_norm - cv_norm
    extra    = cv_norm - job_norm  # CV has but job doesn't ask for

    coverage     = len(matched) / max(len(job_norm), 1)
    overlap_ratio= len(matched) / max(len(cv_norm), 1)

    return {
        "matched":       sorted(matched),
        "missing":       sorted(missing),
        "extra":         sorted(extra),
        "coverage":      round(coverage, 3),
        "overlap_ratio": round(overlap_ratio, 3),
    }
