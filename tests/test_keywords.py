"""
tests/test_keywords.py
══════════════════════════════════════════════════════════════════
Unit tests for keyword extraction and normalization.
Run: pytest tests/ -v
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


# ══════════════════════════════════════════════════════════════════
#  keyword_normalizer
# ══════════════════════════════════════════════════════════════════

class TestKeywordNormalizer:
    def setup_method(self):
        from ml.model.keyword_normalizer import normalize, normalize_set, extract_all_phrases, compare_keyword_sets
        self.normalize        = normalize
        self.normalize_set    = normalize_set
        self.extract_phrases  = extract_all_phrases
        self.compare          = compare_keyword_sets

    def test_rest_variants(self):
        assert self.normalize("REST") == "rest_api"
        assert self.normalize("REST API") == "rest_api"
        assert self.normalize("RESTful API") == "rest_api"
        assert self.normalize("restful") == "rest_api"
        assert self.normalize("REST APIs") == "rest_api"

    def test_cicd_variants(self):
        assert self.normalize("CI/CD") == "ci_cd"
        assert self.normalize("ci/cd") == "ci_cd"
        assert self.normalize("Continuous Integration") == "ci_cd"
        assert self.normalize("continuous delivery") == "ci_cd"

    def test_kubernetes(self):
        assert self.normalize("K8s") == "kubernetes"
        assert self.normalize("k8s") == "kubernetes"
        assert self.normalize("Kubernetes") == "kubernetes"

    def test_cpp_csharp(self):
        assert self.normalize("C++") == "cpp"
        assert self.normalize("c++") == "cpp"
        assert self.normalize("C#") == "csharp"

    def test_golang(self):
        assert self.normalize("Golang") == "go"
        assert self.normalize("golang") == "go"

    def test_nodejs(self):
        assert self.normalize("Node.js") == "nodejs"
        assert self.normalize("node.js") == "nodejs"

    def test_normalize_set(self):
        terms = ["REST API", "K8s", "Docker", "CI/CD"]
        result = self.normalize_set(terms)
        assert "rest_api" in result
        assert "kubernetes" in result
        assert "docker" in result
        assert "ci_cd" in result

    def test_extract_phrases(self):
        text = "We use REST API, CI/CD pipelines, and Kubernetes for deployment"
        phrases = self.extract_phrases(text)
        assert "rest_api" in phrases
        assert "ci_cd" in phrases
        assert "kubernetes" in phrases

    def test_compare_keyword_sets(self):
        cv_kw  = ["Python", "Docker", "REST API", "K8s"]
        job_kw = ["Python", "Kubernetes", "GraphQL", "CI/CD"]
        result = self.compare(cv_kw, job_kw)

        assert "python" in result["matched"]
        assert "kubernetes" in result["matched"]   # K8s → kubernetes
        assert "graphql" in result["missing"]
        assert "ci_cd" in result["missing"]
        assert 0 < result["coverage"] <= 1.0


# ══════════════════════════════════════════════════════════════════
#  keyword_extractor
# ══════════════════════════════════════════════════════════════════

class TestKeywordExtractor:
    def setup_method(self):
        from ml.model.keyword_extractor import (
            extract_job_keywords, missing_keywords_smart, matched_keywords_smart
        )
        self.extract    = extract_job_keywords
        self.missing    = missing_keywords_smart
        self.matched    = matched_keywords_smart

    def test_tech_keywords_extracted(self):
        text = """
        We're looking for a Senior SDET with experience in Python, pytest,
        Docker, Kubernetes, and GitLab CI. Knowledge of CI/CD pipelines
        and automated testing frameworks is required. REST API testing
        experience is a plus.
        """
        kws = self.extract(text, top_n=20)
        words = [k.word for k in kws]
        assert "python" in words
        assert "pytest" in words
        assert "docker" in words
        assert "kubernetes" in words

    def test_boilerplate_filtered(self):
        text = """
        Join our team! Apply now. We offer an amazing opportunity to work
        with a dynamic team. You will collaborate with colleagues and
        develop your skills. Working student position available.
        """
        kws = self.extract(text, top_n=20)
        words = [k.word for k in kws]
        # These should be filtered out
        assert "apply" not in words
        assert "team" not in words
        assert "working" not in words
        assert "opportunity" not in words

    def test_url_noise_filtered(self):
        text = "Visit amazon.jobs for more info. See https://example.com/tools"
        kws = self.extract(text, top_n=20)
        words = [k.word for k in kws]
        assert "amazon.jobs" not in words
        assert "https" not in words

    def test_tech_category(self):
        text = "Python, pytest, Docker, Kubernetes required"
        kws = self.extract(text, top_n=10)
        tech_kws = [k for k in kws if k.category == "tech"]
        assert len(tech_kws) >= 2

    def test_missing_keywords(self):
        cv_data = {
            "buzzwords": ["python", "docker", "pytest"],
            "tech_skills": {"Languages": ["Python"], "Tools": ["Docker", "pytest"]},
            "experience": [],
            "summary": "",
        }
        job = {
            "title": "Senior SDET",
            "description": "Python, pytest, Docker, Kubernetes, Terraform required. GitLab CI experience needed.",
        }
        missing = self.missing(cv_data, job)
        words = [m["word"] for m in missing]
        assert "kubernetes" in words or "terraform" in words
        assert "python" not in words    # already in CV
        assert "docker" not in words    # already in CV


# ══════════════════════════════════════════════════════════════════
#  experience.py
# ══════════════════════════════════════════════════════════════════

class TestExperience:
    def setup_method(self):
        from ml.model.experience import (
            parse_period, job_required_years, cv_years_of_experience,
            experience_match_score
        )
        self.parse_period   = parse_period
        self.job_req        = job_required_years
        self.cv_years       = cv_years_of_experience
        self.match_score    = experience_match_score

    def test_parse_period_mm_yyyy(self):
        start, end = self.parse_period("09.2022-PRESENT")
        assert start is not None
        assert start.year == 2022
        assert start.month == 9
        assert end is not None  # today

    def test_parse_period_yyyy(self):
        start, end = self.parse_period("2016-2020")
        assert start is not None
        assert start.year == 2016
        assert end.year == 2020

    def test_parse_period_en_dashes(self):
        start, end = self.parse_period("12.2021–07.2022")
        assert start.month == 12
        assert end.month == 7

    def test_job_required_years_plus(self):
        text = "We require 5+ years of experience in test automation"
        result = self.job_req(text)
        assert result["stated"] is True
        assert result["required_min"] == 5

    def test_job_required_years_range(self):
        text = "3-5 years experience required"
        result = self.job_req(text)
        assert result["stated"] is True
        assert result["required_min"] == 3
        assert result["required_max"] == 5

    def test_job_required_years_minimum(self):
        text = "minimum 4 years of relevant experience"
        result = self.job_req(text)
        assert result["stated"] is True
        assert result["required_min"] == 4

    def test_job_required_years_none(self):
        text = "We are looking for a passionate engineer to join our team"
        result = self.job_req(text)
        assert result["stated"] is False
        assert result["required_min"] == 0

    def test_cv_years_experience(self):
        from datetime import date
        experience = [
            {"title": "Senior SDET, Mercedes-Benz", "period": "09.2022-PRESENT", "description": []},
            {"title": "Test Automation Engineer, Zentist", "period": "12.2021-07.2022", "description": []},
            {"title": "Lead QA, Uscreen", "period": "02.2020-12.2021", "description": []},
            {"title": "SR. SDET, IVI", "period": "05.2016-11.2020", "description": []},
        ]
        result = self.cv_years("Senior SDET", experience)
        assert result["n_positions"] == 4
        assert result["total_years"] > 8
        assert result["relevant_years"] > 8
        assert result["earliest_relevant"] is not None

    def test_experience_match_score_match(self):
        experience = [
            {"title": "SDET", "period": "2016-PRESENT", "description": []},
        ]
        job_text = "We require 5+ years of experience"
        result = self.match_score(experience, job_text, "SDET")
        # 8+ years vs 5+ required → match
        assert result["match_label"] == "match"
        assert result["score"] >= 0.8

    def test_experience_match_score_underqualified(self):
        experience = [
            {"title": "Junior QA", "period": "2023-PRESENT", "description": []},
        ]
        job_text = "Minimum 5 years of experience required"
        result = self.match_score(experience, job_text, "QA")
        assert result["match_label"] in ("underqualified", "significantly_underqualified")
        assert result["score"] < 0.5


# ══════════════════════════════════════════════════════════════════
#  cv_parser
# ══════════════════════════════════════════════════════════════════

class TestCVParser:
    def setup_method(self):
        from backend.cv_parser import _extract_buzzwords, _is_tech_token, _clean_line
        self.extract    = _extract_buzzwords
        self.is_tech    = _is_tech_token
        self.clean_line = _clean_line

    def test_is_tech_token_whitelist(self):
        assert self.is_tech("python") is True
        assert self.is_tech("Docker") is True
        assert self.is_tech("kubernetes") is True
        assert self.is_tech("pytest") is True

    def test_is_tech_token_cpp(self):
        assert self.is_tech("C++") is True
        assert self.is_tech("C#") is True

    def test_is_tech_token_rejects_noise(self):
        assert self.is_tech("amazon.jobs") is False
        assert self.is_tech("http") is False
        assert self.is_tech("lab126") is False
        assert self.is_tech("experience") is False

    def test_clean_line_removes_urls(self):
        line = "See https://example.com for details"
        result = self.clean_line(line)
        assert "https" not in result
        assert "example.com" not in result

    def test_clean_line_removes_bullets(self):
        assert self.clean_line("• Python, Docker") == "Python, Docker"
        assert self.clean_line("- Testing framework") == "Testing framework"

    def test_extract_buzzwords_clean(self):
        tech = {
            "Languages": ["Python", "Kotlin", "Ruby", "Bash"],
            "Frameworks": ["pytest", "Selenium", "Cypress"],
            "CI/CD": ["GitLab CI", "Jenkins", "GitHub Actions"],
        }
        bws = self.extract(tech, [])
        # Good buzzwords
        assert "python" in bws
        assert "pytest" in bws
        assert "selenium" in bws
        # Should not contain garbage
        assert "amazon.jobs" not in bws
        assert "http" not in bws

    def test_extract_buzzwords_from_experience(self):
        tech = {}
        exp = [
            {
                "title": "SDET",
                "period": "2022-PRESENT",
                "description": [
                    "Built Python-based automation using pytest and Docker",
                    "Integrated with GitLab CI/CD pipelines",
                    "Kubernetes deployment testing",
                ]
            }
        ]
        bws = self.extract(tech, exp)
        assert "python" in bws
        assert "pytest" in bws
        assert "docker" in bws
        assert "kubernetes" in bws


# ══════════════════════════════════════════════════════════════════
#  matcher.py — integration-level
# ══════════════════════════════════════════════════════════════════

class TestMatcher:
    def setup_method(self):
        from backend.matcher import _heuristic_score, _seniority_score, _title_similarity
        self.heuristic  = _heuristic_score
        self.seniority  = _seniority_score
        self.title_sim  = _title_similarity

    def test_title_similarity_exact(self):
        score = self.title_sim("Senior SDET", "Senior Software Development Engineer in Test")
        assert score > 0.3  # Should find role overlap

    def test_title_similarity_same(self):
        score = self.title_sim("Senior SDET", "Senior SDET")
        assert score > 0.9

    def test_seniority_match_same(self):
        score = self.seniority("Senior Engineer", "Senior SDET")
        assert score == 1.0

    def test_seniority_mismatch_intern(self):
        score = self.seniority("Senior Engineer", "Intern")
        assert score < 0.3

    def test_seniority_one_level(self):
        score = self.seniority("Senior Engineer", "Lead Engineer")
        assert score == 0.6

    def test_heuristic_score_good_match(self):
        cv_data = {
            "title": "Senior SDET",
            "buzzwords": ["python", "pytest", "docker", "kubernetes", "gitlab"],
        }
        job = {
            "title": "Senior Software Development Engineer in Test",
            "description": "Python, pytest, Docker, Kubernetes, GitLab CI required",
        }
        result = self.heuristic(cv_data, job)
        assert result["score"] > 40

    def test_heuristic_score_poor_match(self):
        cv_data = {
            "title": "Senior SDET",
            "buzzwords": ["python", "pytest"],
        }
        job = {
            "title": "Working Student Intern",
            "description": "No experience needed, entry level position",
        }
        result = self.heuristic(cv_data, job)
        # Working student vs Senior SDET → seniority mismatch should penalize
        assert result["score_breakdown"]["Seniority"] < 50


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


# ══════════════════════════════════════════════════════════════════
#  location.py
# ══════════════════════════════════════════════════════════════════

class TestLocation:
    def setup_method(self):
        from ml.model.location import (
            extract_location, location_match_score,
            location_from_cv, location_from_job,
        )
        self.extract = extract_location
        self.match   = location_match_score
        self.from_cv = location_from_cv
        self.from_job= location_from_job

    def test_extract_berlin(self):
        loc = self.extract("Germany, Berlin | +49 176 12345")
        assert loc["city"]    == "berlin"
        assert loc["country"] == "germany"

    def test_extract_munich(self):
        loc = self.extract("Location: Munich, Bavaria, Germany")
        assert loc["city"]    == "munich"
        assert loc["country"] == "germany"

    def test_extract_remote(self):
        loc = self.extract("Remote from Canada, Germany, Ireland")
        assert loc["remote"] is True

    def test_extract_deu_code(self):
        loc = self.extract("Berlin, Berlin, DEU")
        assert loc["country"] == "germany"

    def test_match_same_city(self):
        cv  = {"city": "berlin",  "country": "germany", "remote": False}
        job = {"city": "berlin",  "country": "germany", "remote": False}
        score, label = self.match(cv, job)
        assert label == "same_city"
        assert score == 1.0

    def test_match_same_country(self):
        cv  = {"city": "berlin",  "country": "germany", "remote": False}
        job = {"city": "munich",  "country": "germany", "remote": False}
        score, label = self.match(cv, job)
        assert label == "same_country"
        assert score == 0.7

    def test_match_remote(self):
        cv  = {"city": "berlin", "country": "germany", "remote": False}
        job = {"city": None,     "country": None,       "remote": True}
        score, label = self.match(cv, job)
        assert label == "remote"
        assert score >= 0.8

    def test_match_different_country(self):
        cv  = {"city": "berlin",    "country": "germany", "remote": False}
        job = {"city": "new_york",  "country": "usa",     "remote": False}
        score, label = self.match(cv, job)
        assert label == "different_country"
        assert score < 0.3

    def test_from_cv_contact(self):
        cv = {"contact": "Germany, Berlin | +49 176 36-25-82-32 | email@test.com",
              "summary": "", "name": ""}
        loc = self.from_cv(cv)
        assert loc["city"]    == "berlin"
        assert loc["country"] == "germany"
