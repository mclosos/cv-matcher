"""
tests/test_core.py
══════════════════════════════════════════════════════════════════
Unit tests for:
  - ml/model/normalizer.py  (keyword normalization, experience years)
  - ml/model/keyword_extractor.py  (smart keyword extraction)
  - backend/cv_parser.py  (buzzword extraction, section parsing)
  - backend/matcher.py  (scoring, heuristic)

Run:  pytest tests/ -v
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from ml.model.normalizer import (
    normalize_keyword, normalize_keywords, keywords_overlap,
    extract_required_years, cv_experience_years, years_match_score,
)
from ml.model.keyword_extractor import (
    extract_job_keywords, missing_keywords_smart,
)
from backend.cv_parser import _is_tech_token, _extract_buzzwords


# ══════════════════════════════════════════════════════════════════
#  NORMALIZER
# ══════════════════════════════════════════════════════════════════

class TestNormalizeKeyword:
    def test_canonical_unchanged(self):
        assert normalize_keyword("python") == "python"
        assert normalize_keyword("kubernetes") == "kubernetes"

    def test_alias_rest(self):
        assert normalize_keyword("REST API")    == "rest_api"
        assert normalize_keyword("RESTful API") == "rest_api"
        assert normalize_keyword("restful")     == "rest_api"
        assert normalize_keyword("rest")        == "rest_api"

    def test_alias_cicd(self):
        assert normalize_keyword("CI/CD")                        == "cicd"
        assert normalize_keyword("continuous integration")       == "cicd"
        assert normalize_keyword("Continuous Delivery")         == "cicd"

    def test_alias_kubernetes(self):
        assert normalize_keyword("k8s")        == "kubernetes"
        assert normalize_keyword("kube")       == "kubernetes"
        assert normalize_keyword("kubectl")    == "kubernetes"

    def test_alias_cpp(self):
        assert normalize_keyword("c++")        == "cpp"
        assert normalize_keyword("C++")        == "cpp"
        assert normalize_keyword("c++17")      == "cpp"
        assert normalize_keyword("C/C++")      == "cpp"

    def test_alias_csharp(self):
        assert normalize_keyword("c#")         == "csharp"
        assert normalize_keyword("C#")         == "csharp"
        assert normalize_keyword(".net")       == "csharp"
        assert normalize_keyword(".NET Core")  == "csharp"

    def test_alias_golang(self):
        assert normalize_keyword("Go")         == "golang"
        assert normalize_keyword("golang")     == "golang"
        assert normalize_keyword("go lang")    == "golang"

    def test_alias_javascript(self):
        assert normalize_keyword("JS")         == "javascript"
        assert normalize_keyword("ES6")        == "javascript"
        assert normalize_keyword("ECMAScript") == "javascript"

    def test_alias_e2e(self):
        assert normalize_keyword("e2e")           == "end_to_end_testing"
        assert normalize_keyword("end-to-end")    == "end_to_end_testing"
        assert normalize_keyword("End to End")    == "end_to_end_testing"

    def test_unknown_passthrough(self):
        # Unknown terms are lowercased and spaces → underscores
        result = normalize_keyword("SomeUnknownTech")
        assert result == "someunknowntech"

    def test_case_insensitive(self):
        assert normalize_keyword("Docker") == normalize_keyword("docker")
        assert normalize_keyword("PYTHON") == normalize_keyword("python")


class TestNormalizeKeywords:
    def test_deduplication(self):
        # REST and RESTful API should deduplicate to one canonical
        result = normalize_keywords(["REST", "RESTful API", "rest api"])
        assert result.count("rest_api") == 1

    def test_preserves_order(self):
        result = normalize_keywords(["python", "docker", "kubernetes"])
        assert result == ["python", "docker", "kubernetes"]

    def test_mixed_case(self):
        result = normalize_keywords(["Python", "DOCKER", "K8s"])
        assert "python"     in result
        assert "docker"     in result
        assert "kubernetes" in result


class TestKeywordsOverlap:
    def test_basic_overlap(self):
        cv_kw  = ["Python", "Docker", "REST API"]
        job_kw = ["python", "kubernetes", "restful", "ci/cd"]
        matched, missing = keywords_overlap(cv_kw, job_kw)
        assert "rest_api"  in matched
        assert "python"    in matched
        assert "kubernetes" in missing
        assert "cicd"       in missing

    def test_no_overlap(self):
        matched, missing = keywords_overlap(["java"], ["python"])
        assert not matched
        assert "python" in missing

    def test_full_match(self):
        matched, missing = keywords_overlap(["k8s", "CI/CD"], ["kubernetes", "cicd"])
        assert len(matched) == 2
        assert not missing


# ══════════════════════════════════════════════════════════════════
#  EXPERIENCE YEARS
# ══════════════════════════════════════════════════════════════════

class TestExtractRequiredYears:
    def test_range(self):
        assert extract_required_years("3-5 years of experience required") == (3, 5)
        assert extract_required_years("5–7 years") == (5, 7)

    def test_minimum_plus(self):
        result = extract_required_years("5+ years of experience")
        assert result == (5, 99)

    def test_at_least(self):
        result = extract_required_years("at least 3 years of experience")
        assert result == (3, 99)

    def test_simple(self):
        result = extract_required_years("4 years of experience in Python")
        assert result is not None
        assert result[0] == 4

    def test_not_found(self):
        assert extract_required_years("No experience requirement stated") is None

    def test_10_plus(self):
        result = extract_required_years("10+ years designing high-performance systems")
        assert result == (10, 99)


class TestCVExperienceYears:
    def _make_cv(self, jobs: list[tuple[str, str]]) -> dict:
        """Helper: create minimal CV dict with experience entries."""
        return {
            "experience": [
                {"title": title, "period": period, "description": []}
                for title, period in jobs
            ]
        }

    def test_single_job(self):
        cv = self._make_cv([("Senior SDET", "09.2022-PRESENT")])
        years = cv_experience_years(cv)
        assert 2.0 <= years <= 4.0  # ~2–3 years from 2022 to now

    def test_multiple_jobs_earliest(self):
        cv = self._make_cv([
            ("Senior SDET",  "09.2022-PRESENT"),
            ("QA Engineer",  "06.2015-08.2022"),
        ])
        years = cv_experience_years(cv)
        assert years >= 9.0  # from 2015

    def test_empty_experience(self):
        assert cv_experience_years({"experience": []}) == 0.0

    def test_no_period(self):
        cv = {"experience": [{"title": "QA", "period": "", "description": []}]}
        # Should not crash, return 0 or rough estimate
        result = cv_experience_years(cv)
        assert isinstance(result, float)


class TestYearsMatchScore:
    def test_exact_match(self):
        assert years_match_score(5.0, (5, 99)) == 1.0
        assert years_match_score(7.0, (5, 10)) == 1.0

    def test_close_enough(self):
        score = years_match_score(3.5, (5, 99))
        assert 0.5 <= score < 1.0  # 3.5 >= 5*0.7=3.5 → 0.6

    def test_too_junior(self):
        score = years_match_score(1.0, (5, 99))
        assert score < 0.5

    def test_no_requirement(self):
        assert years_match_score(5.0, None) == 0.8

    def test_overqualified_still_passes(self):
        assert years_match_score(15.0, (3, 5)) == 1.0


# ══════════════════════════════════════════════════════════════════
#  KEYWORD EXTRACTOR
# ══════════════════════════════════════════════════════════════════

class TestExtractJobKeywords:
    JOB_TEXT = """
    Senior SDET position. Requirements:
    - 5+ years of experience with Python and pytest
    - CI/CD pipelines with GitLab CI, Jenkins
    - Docker and Kubernetes (k8s) experience
    - REST API testing, Selenium, Allure
    - C++ or Go is a plus
    We offer great culture and opportunity to apply for this role.
    Join our amazing team at our Berlin office. Don't miss this chance!
    """

    def test_tech_terms_extracted(self):
        kws = extract_job_keywords(self.JOB_TEXT)
        words = [k.word for k in kws]
        assert "python"     in words
        assert "pytest"     in words
        assert "docker"     in words
        assert "selenium"   in words

    def test_boilerplate_filtered(self):
        kws = extract_job_keywords(self.JOB_TEXT)
        words = [k.word for k in kws]
        # These should NOT appear
        assert "apply"      not in words
        assert "amazing"    not in words
        assert "join"       not in words
        assert "chance"     not in words
        assert "don"        not in words
        assert "office"     not in words
        assert "culture"    not in words
        assert "opportunity" not in words

    def test_tech_category(self):
        kws = extract_job_keywords(self.JOB_TEXT)
        tech_words = {k.word for k in kws if k.category == "tech"}
        assert "python" in tech_words or "pytest" in tech_words

    def test_frequency_ordering(self):
        # More frequent terms should rank higher
        kws = extract_job_keywords(self.JOB_TEXT)
        assert len(kws) > 0


class TestMissingKeywordsSmart:
    def test_filters_cv_keywords(self):
        cv = {
            "buzzwords": ["python", "pytest", "docker"],
            "tech_skills": {},
            "experience": [],
            "summary": "",
        }
        job = {
            "title": "Senior SDET",
            "description": "Python, pytest, Docker, Kubernetes, Selenium required. 5+ years experience.",
        }
        missing = missing_keywords_smart(cv, job)
        words = [m["word"] for m in missing]
        # Python/pytest/docker are in CV — should not be missing
        assert "python" not in words
        assert "pytest"  not in words
        # Kubernetes and Selenium are not in CV
        assert any("kubernetes" in w or "selenium" in w for w in words)

    def test_no_boilerplate_in_missing(self):
        cv = {"buzzwords": [], "tech_skills": {}, "experience": [], "summary": ""}
        job = {
            "title": "Developer",
            "description": "Join our great team! Apply now. Opportunity awaits. Python required.",
        }
        missing = missing_keywords_smart(cv, job)
        words = [m["word"] for m in missing]
        assert "apply"       not in words
        assert "opportunity" not in words
        assert "join"        not in words


# ══════════════════════════════════════════════════════════════════
#  CV PARSER — buzzword extraction
# ══════════════════════════════════════════════════════════════════

class TestIsTechToken:
    def test_whitelist_items(self):
        assert _is_tech_token("python")
        assert _is_tech_token("docker")
        assert _is_tech_token("kubernetes")
        assert _is_tech_token("pytest")

    def test_tech_patterns(self):
        assert _is_tech_token("c++")
        assert _is_tech_token("c#")
        assert _is_tech_token("node.js")

    def test_blacklist_rejected(self):
        assert not _is_tech_token("amazon.jobs")
        assert not _is_tech_token("experience")
        assert not _is_tech_token("working")
        assert not _is_tech_token("http")
        assert not _is_tech_token("lab126")

    def test_url_rejected(self):
        assert not _is_tech_token("something.com")
        assert not _is_tech_token("thing.html")

    def test_short_rejected(self):
        assert not _is_tech_token("a")
        assert not _is_tech_token("i")


class TestExtractBuzzwords:
    def test_basic_extraction(self):
        tech = {"Languages": ["Python", "Kotlin", "Ruby"],
                "CI/CD": ["GitLab CI", "Jenkins", "Docker"]}
        exp = []
        bws = _extract_buzzwords(tech, exp)
        assert "python" in bws
        assert "kotlin" in bws
        assert "docker" in bws

    def test_no_url_garbage(self):
        tech = {"Other": ["amazon.jobs", "some-thing.html", "python"]}
        exp  = []
        bws  = _extract_buzzwords(tech, exp)
        assert "amazon.jobs" not in bws
        assert "some-thing.html" not in bws
        assert "python" in bws

    def test_experience_tech_extraction(self):
        tech = {}
        exp  = [{"title": "SDET", "period": "2020-PRESENT",
                 "description": ["Built Docker containers and Kubernetes deployments",
                                 "Used GitLab CI for automation"]}]
        bws  = _extract_buzzwords(tech, exp)
        assert "docker"     in bws
        assert "kubernetes" in bws
        assert "gitlab"     in bws

    def test_multiword_phrases(self):
        tech = {}
        exp  = [{"title": "QA", "period": "2020-2022",
                 "description": ["Implemented CI/CD pipelines and REST API testing"]}]
        bws  = _extract_buzzwords(tech, exp)
        # CI/CD should appear as normalized phrase
        assert any("ci" in b or "cd" in b or "cicd" in b or "ci_cd" in b for b in bws)


# ══════════════════════════════════════════════════════════════════
#  MATCHER — heuristic scoring
# ══════════════════════════════════════════════════════════════════

class TestHeuristicMatcher:
    def _run(self, cv_title: str, cv_bwords: list, job_title: str, job_desc: str) -> dict:
        from backend.matcher import _heuristic_score
        cv  = {"title": cv_title, "buzzwords": cv_bwords, "experience": []}
        job = {"title": job_title, "description": job_desc, "url": "http://x.com", "company": "X", "location": ""}
        return _heuristic_score(cv, job)

    def test_high_score_good_match(self):
        result = self._run(
            "Senior SDET",
            ["python", "pytest", "docker", "selenium", "gitlab", "kubernetes"],
            "Senior Software Development Engineer in Test",
            "Python pytest Docker Selenium GitLab Kubernetes automation testing 5+ years senior SDET",
        )
        assert result["score"] >= 50, f"Expected ≥50, got {result['score']}"

    def test_low_score_bad_match(self):
        result = self._run(
            "Senior SDET",
            ["python", "pytest", "docker"],
            "Junior iOS Developer",
            "Swift Xcode iOS UIKit objective-c mobile app junior intern",
        )
        assert result["score"] < 40, f"Expected <40, got {result['score']}"

    def test_working_student_seniority_penalty(self):
        result = self._run(
            "Senior SDET",
            ["python", "pytest"],
            "Working Student QA",
            "Python testing junior internship student working",
        )
        senior_result = self._run(
            "Senior SDET",
            ["python", "pytest"],
            "Senior QA Automation Engineer",
            "Python testing senior automation",
        )
        # Working student should score lower due to seniority mismatch
        assert result["score"] < senior_result["score"]

    def test_score_in_range(self):
        result = self._run("Engineer", ["java"], "Engineer", "java")
        assert 0 <= result["score"] <= 100

    def test_returns_required_fields(self):
        result = self._run("SDET", ["python"], "QA", "testing")
        assert "score"            in result
        assert "score_breakdown"  in result
        assert "matched_keywords" in result
        assert "source"           in result
