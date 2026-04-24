"""
ml/model/normalizer.py - Buzzword normalization
Maps REST/RESTful API/REST API → rest_api, C++/cpp → cpp, etc.
"""
from __future__ import annotations
import re

ALIASES: dict[str, list[str]] = {
    "rest_api":         ["restful api","rest api","restful","rest apis","restful apis","rest-api","http api"],
    "graphql":          ["graph ql","graphql api"],
    "grpc":             ["protocol buffers","protobuf"],
    "openapi":          ["open api","swagger","swagger ui"],
    "cpp":              ["c++","c plus plus","cplusplus"],
    "csharp":           ["c#","c sharp","dotnet",".net","dot net","asp.net"],
    "python":           ["python3","python 3","py"],
    "javascript":       ["js","ecmascript","es6","es2015","es2020"],
    "typescript":       ["ts","type script"],
    "golang":           ["go lang","go language"],
    "nodejs":           ["node.js","node js","node","npm"],
    "ruby":             ["ruby on rails","rails","ror"],
    "java":             ["java se","java ee","java 8","java 11","java 17","java 21"],
    "bash":             ["bash scripting","shell scripting","shell script","zsh"],
    "ci_cd":            ["ci/cd","ci cd","ci-cd","continuous integration","continuous delivery",
                         "continuous deployment","continuous integration/continuous delivery"],
    "github_actions":   ["github actions","gh actions"],
    "gitlab_ci":        ["gitlab ci","gitlab-ci","gitlab ci/cd",".gitlab-ci"],
    "jenkins":          ["jenkins pipeline","jenkinsfile"],
    "docker":           ["dockerfile","docker container","docker compose","docker-compose"],
    "kubernetes":       ["k8s","kube","kubectl","kubernetes cluster"],
    "aws":              ["amazon web services","amazon aws","aws cloud"],
    "gcp":              ["google cloud","google cloud platform"],
    "azure":            ["microsoft azure","azure cloud","ms azure"],
    "postgresql":       ["postgres","psql","pg"],
    "mysql":            ["my sql","mariadb","maria db"],
    "mongodb":          ["mongo","mongo db"],
    "elasticsearch":    ["elastic search","elastic","opensearch"],
    "kafka":            ["apache kafka","kafka streams"],
    "tdd":              ["test driven development","test-driven development","test driven"],
    "bdd":              ["behavior driven development","behaviour driven development","bdd testing"],
    "e2e_testing":      ["end-to-end testing","end to end testing","e2e test","e2e tests","end-to-end","e2e"],
    "unit_testing":     ["unit test","unit tests","unit testing"],
    "integration_testing": ["integration test","integration tests"],
    "selenium":         ["selenium webdriver","selenium grid"],
    "agile":            ["agile development","agile methodology","agile/scrum"],
    "devops":           ["dev ops","devops culture","devsecops"],
    "microservices":    ["micro services","microservice architecture","service oriented"],
    "machine_learning": ["ml","machine learning algorithms"],
    "deep_learning":    ["neural networks","neural network","dl"],
    "llm":              ["large language model","large language models","llms"],
    "pytorch":          ["torch","pytorch framework"],
    "tensorflow":       ["tf","tensorflow 2"],
    "nlp":              ["natural language processing","text processing"],
    "git":              ["git version control","git flow","gitflow","version control"],
    "linux":            ["linux systems","ubuntu","debian","centos","rhel","linux administration"],
    "allure":           ["allure report","allure reports","allure framework"],
    "jira":             ["jira software","atlassian jira"],
}

_LOOKUP: dict[str, str] = {}

def _build():
    for canonical, surfaces in ALIASES.items():
        _LOOKUP[canonical.replace("_"," ")] = canonical
        _LOOKUP[canonical] = canonical
        for s in surfaces:
            _LOOKUP[s.strip().lower()] = canonical

_build()

def normalize(term: str) -> str:
    cleaned = term.strip().lower()
    if cleaned in _LOOKUP:
        return _LOOKUP[cleaned]
    cleaned2 = re.sub(r"[^a-z0-9 ]", "", cleaned).strip()
    return _LOOKUP.get(cleaned2, cleaned)

def normalize_set(terms: list[str]) -> set[str]:
    return {normalize(t) for t in terms if t and t.strip()}

def overlap_normalized(cv_terms: list[str], job_terms: list[str]) -> tuple[set, set, set]:
    cv_norm  = normalize_set(cv_terms)
    job_norm = normalize_set(job_terms)
    return cv_norm & job_norm, job_norm - cv_norm, cv_norm - job_norm
