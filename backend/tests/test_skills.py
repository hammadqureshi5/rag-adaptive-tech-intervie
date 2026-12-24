import numpy as np
import pytest

from app.models.schemas import CVProfile, CVSkill, JDProfile, JDSkill, MatchedSkill
from app.skills.matching import match_skills
from app.skills.planner import allocate_budget, build_plan, starting_tier
from app.skills.taxonomy import Taxonomy


def skill(key, requirement="required", status="matched", level=None):
    weight = {"required": 1.0, "preferred": 0.5, "none": 0.0}[requirement]
    return MatchedSkill(key=key, display=key, known=True, status=status, requirement=requirement,
                        weight=weight, claimed_level=level)


@pytest.mark.parametrize("raw, key", [
    ("ReactJS", "react"), ("react.js", "react"), (" Python 3.11 ", "python"), ("Python programming", "python"),
    ("k8s", "kubernetes"), ("RESTful APIs", "rest_api"), ("C#", "csharp"), ("C++", "cpp"), ("C", "c"),
    ("Postgres", "postgresql")])
def test_alias_normalisation(taxonomy, raw, key):
    result = taxonomy.normalise(raw)
    assert (result.key, result.method) == (key, "alias")


def test_taxonomy_size(taxonomy):
    assert len(taxonomy.entries) >= 80


def test_duplicate_alias_is_rejected():
    entry = lambda name: {"display": name, "aliases": ["same"], "domain": "x"}
    with pytest.raises(ValueError, match="same"):
        Taxonomy({"a": entry("A"), "b": entry("B")})


@pytest.mark.parametrize("similarity, known", [(0.80, True), (0.79, False)])
def test_embedding_threshold_is_inclusive(similarity, known):
    class Stub:
        def encode(self, texts, cache=False):
            return np.array([[1.0, 0.0] if t == "Alpha" else [similarity, 0.0] for t in texts])

    result = Taxonomy({"alpha": {"display": "Alpha", "aliases": [], "domain": "x"}}, Stub(), 0.80).normalise("other")
    assert result.known is known
    assert result.method == ("embedding" if known else "unknown")


def test_scan_ignores_ordinary_words(taxonomy):
    assert taxonomy.scan("I go to the rest of the team to express ideas") == []
    assert [k for k, _ in taxonomy.scan("Go and REST with JavaScript")] == ["go", "rest_api", "javascript"]


def test_matching_statuses_weights_and_merging(taxonomy):
    cv = CVProfile(skills=[
        CVSkill(name="reactjs", evidence="short", claimed_level="beginner"),
        CVSkill(name="React", evidence="a longer piece of evidence", claimed_level="advanced"),
        CVSkill(name="Docker", evidence="used it")])
    jd = JDProfile(title="t", seniority="mid",
                   required_skills=[JDSkill(name="React.js", context="ui"), JDSkill(name="SQL")],
                   preferred_skills=[JDSkill(name="react"), JDSkill(name="Obscure Tool")])
    result = {s.key: s for s in match_skills(cv, jd, taxonomy, 1.0, 0.5)}
    assert {k: (s.status, s.weight) for k, s in result.items()} == {
        "react": ("matched", 1.0), "sql": ("missing", 1.0), "obscure tool": ("missing", 0.5), "docker": ("cv_only", 0.0)}
    assert result["react"].claimed_level == "advanced"
    assert result["react"].cv_evidence == "a longer piece of evidence"
    assert not result["obscure tool"].known


def test_allocation_is_proportional_and_exact():
    skills = [skill("a"), skill("b"), skill("c", "preferred"), skill("d", "none", "cv_only")]
    assert allocate_budget(skills, 10, 4) == {"a": 4, "b": 4, "c": 2, "d": 0}


def test_every_required_skill_gets_a_question():
    skills = [skill(k) for k in "abcdefg"] + [skill("p", "preferred")]
    alloc = allocate_budget(skills, 8, 4)
    assert sum(alloc.values()) == 8 and all(alloc[k] >= 1 for k in "abcdefg")


def test_more_required_skills_than_budget_keeps_jd_order():
    assert allocate_budget([skill(k) for k in "abcd"], 2, 4) == {"a": 1, "b": 1, "c": 0, "d": 0}


def test_cv_only_skills_use_leftover_budget():
    assert allocate_budget([skill("a"), skill("x", "none", "cv_only"), skill("y", "none", "cv_only")], 5, 4) == {
        "a": 4, "x": 1, "y": 0}


@pytest.mark.parametrize("status, level, seniority, tier", [
    ("missing", None, "senior", 1), ("matched", "advanced", "senior", 3), ("matched", "advanced", "junior", 2),
    ("matched", None, "mid", 2), ("matched", None, "junior", 1), ("matched", "beginner", "senior", 1)])
def test_starting_tier(settings, status, level, seniority, tier):
    assert starting_tier(skill("a", status=status, level=level), seniority, settings.planner) == tier


def test_plan_sets_p0_from_tier(settings):
    plan = build_plan([skill("a", level="advanced"), skill("b", status="missing")], "senior", settings.planner)
    assert [(s.start_tier, s.p0) for s in plan.skills] == [(3, 0.75), (1, 0.25)]
    assert plan.total_budget == 12
