"""Tests for ml/model/normalizer.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from ml.model.normalizer import normalize, normalize_set, overlap_normalized

class TestNormalize:
    def test_rest_variations(self):
        assert normalize("RESTful API") == "rest_api"
        assert normalize("REST API")    == "rest_api"
        assert normalize("restful")     == "rest_api"
        assert normalize("rest apis")   == "rest_api"

    def test_cpp(self):
        assert normalize("C++") == "cpp"
        assert normalize("c++") == "cpp"

    def test_csharp(self):
        assert normalize("C#")    == "csharp"
        assert normalize(".NET")  == "csharp"

    def test_cicd(self):
        assert normalize("CI/CD")                        == "ci_cd"
        assert normalize("continuous integration")       == "ci_cd"
        assert normalize("Continuous Delivery")          == "ci_cd"

    def test_kubernetes(self):
        assert normalize("k8s")       == "kubernetes"
        assert normalize("kubectl")   == "kubernetes"

    def test_nodejs(self):
        assert normalize("Node.js")   == "nodejs"
        assert normalize("node js")   == "nodejs"

    def test_unknown_passthrough(self):
        # Unknown terms should come back lowercased/cleaned
        assert normalize("pytest") == "pytest"
        assert normalize("selenium") == "selenium"

    def test_normalize_set(self):
        s = normalize_set(["C++", "RESTful API", "k8s", "pytest"])
        assert "cpp"        in s
        assert "rest_api"   in s
        assert "kubernetes" in s
        assert "pytest"     in s

    def test_overlap_normalized(self):
        cv  = ["C++", "REST API", "docker", "pytest"]
        job = ["c++", "restful", "kubernetes", "pytest"]
        matched, missing, extra = overlap_normalized(cv, job)
        assert "cpp"        in matched
        assert "rest_api"   in matched
        assert "pytest"     in matched
        assert "kubernetes" in missing
        assert "docker"     in extra
