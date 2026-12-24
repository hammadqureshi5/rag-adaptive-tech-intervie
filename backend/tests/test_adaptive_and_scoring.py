import ast

import numpy as np
import pytest

from app.adaptive.engine import next_tier, update_proficiency
from app.adaptive.selector import claim_confirmed, priority, select_next
from app.adaptive.stop_rule import is_stable, stop_reason
from app.core.settings import ROOT
from app.models.schemas import (AnswerRecord, InterviewQuestion, KeyPoint, ScoreResult, SkillPlan, SkillState)
from app.report.fit_score import demonstrated_tier, evidence_only, fit_score, verdict
from app.scoring.calibration import Calibrator
from app.scoring.keypoint_scorer import KeyPointScorer, split_units, weighted_score


def make_state(key="s", weight=1.0, budget=3, claimed=None, status="matched", requirement="required", answers=()):
    """answers: (score, tier, p_before, p_after)"""
    plan = SkillPlan(key=key, display=key, known=True, status=status, requirement=requirement, weight=weight,
                     claimed_level=claimed, budget=budget, start_tier=1, p0=0.5)
    records = [AnswerRecord(
        question=InterviewQuestion(id=str(i), text="q", skill=key, tier=tier, bloom_level="apply", source="bank",
                                   reference_answers=["r"], key_points=[KeyPoint(text="k")]),
        answer="a", result=ScoreResult(raw=s, score=s, calibrated=False, key_points=[]), p_before=before,
        p_after=after, tier_before=tier, tier_after=tier, elapsed_s=1, late=False)
        for i, (s, tier, before, after) in enumerate(answers)]
    return SkillState(plan=plan, p=0.5, tier=1, budget=budget, answers=records)


# ---- P_t and tiers ----
def test_proficiency_update():
    assert update_proficiency(0.5, 1.0, 0.4) == 0.7
    assert update_proficiency(0.25, 0.5, 0.4) == 0.35
    with pytest.raises(ValueError):
        update_proficiency(0.5, 1.1, 0.4)


@pytest.mark.parametrize("p, tier, expected", [
    (0.70, 1, 2), (0.6999, 1, 1), (0.70, 3, 3), (0.35, 2, 1), (0.3501, 2, 2), (0.35, 1, 1), (0.5, 2, 2)])
def test_tier_thresholds_are_inclusive(p, tier, expected):
    assert next_tier(p, tier, 0.70, 0.35) == expected


# ---- Selection ----
def test_priority_formula():
    assert priority(1.0, 0, True, 0.25) == 1.25
    assert priority(0.5, 1, False, 0.25) == 0.25


def test_select_next_order():
    fresh, asked = make_state("fresh"), make_state("asked", answers=[(0.5, 1, 0.5, 0.5)])
    assert select_next([asked, fresh], 0.7, 0.25).plan.key == "fresh"
    claimed = make_state("claimed", claimed="advanced")
    assert select_next([fresh, claimed], 0.7, 0.25).plan.key == "claimed"
    assert select_next([make_state("x"), make_state("y")], 0.7, 0.25).plan.key == "x"
    assert select_next([make_state(budget=0)], 0.7, 0.25) is None


def test_claim_needs_a_good_answer_at_the_claimed_tier():
    assert not claim_confirmed(make_state(claimed="advanced", answers=[(0.9, 2, 0.5, 0.6)]), 0.7)
    assert claim_confirmed(make_state(claimed="advanced", answers=[(0.7, 3, 0.5, 0.6)]), 0.7)
    assert claim_confirmed(make_state(claimed=None), 0.7)


# ---- Stop rule ----
STABLE = [(0.5, 1, 0.50, 0.52), (0.5, 1, 0.52, 0.53)]


def test_stability_needs_both_last_changes_small():
    assert is_stable(make_state(answers=STABLE), 0.05, 2)
    assert not is_stable(make_state(answers=[(0.9, 1, 0.5, 0.6), STABLE[1]]), 0.05, 2)
    assert not is_stable(make_state(answers=[STABLE[0], (0.5, 1, 0.50, 0.55)]), 0.05, 2)  # strictly below epsilon
    assert not is_stable(make_state(answers=STABLE[:1]), 0.05, 2)


def test_stop_reasons():
    rule = dict(epsilon=0.05, min_answers=2, session_limit_s=1800)
    preferred = make_state("p", requirement="preferred")
    assert stop_reason([make_state(answers=STABLE), preferred], 10, **rule) == "estimates_stable"
    assert stop_reason([make_state(), preferred], 10, **rule) is None
    assert stop_reason([make_state(budget=0)], 10, **rule) == "budget_used"
    assert stop_reason([make_state()], 1800, **rule) == "time_limit"
    assert stop_reason([preferred], 10, **rule) is None  # no required skills: never "stable"


# ---- Scoring ----
class VectorEmbedder:
    VECTORS = {"one.": [1, 0], "two.": [0, 1], "K1": [1, 0], "K2": [0.6, 0.8], "K3": [-1, 0], "x = 1\ny = 2": [0, 1]}

    def encode(self, texts, cache=False):
        return np.array([self.VECTORS[t] for t in texts], dtype=float)


def test_split_units_keeps_code_whole():
    answer = "Use a set, e.g. for lookups. It is fast!\n- bullet point\n```python\na = 1\nb = 2\n```\nDone."
    assert split_units(answer) == ["Use a set, e.g. for lookups.", "It is fast!", "bullet point", "a = 1\nb = 2", "Done."]
    assert split_units("  \n ... ") == []
    assert split_units("```\nunclosed") == ["unclosed"]


def test_key_point_score_uses_best_unit_and_weights():
    scorer = KeyPointScorer(VectorEmbedder(), Calibrator(), 0.55)
    result = scorer.score("one. two.", [KeyPoint(text="K1", weight=3), KeyPoint(text="K2", weight=1)])
    assert [k.similarity for k in result.key_points] == pytest.approx([1.0, 0.8])
    assert result.raw == pytest.approx((3 * 1.0 + 0.8) / 4)
    assert result.key_points[1].best_unit == "two."


def test_negative_similarity_is_zero_and_empty_answer_scores_zero():
    scorer = KeyPointScorer(VectorEmbedder(), Calibrator("linear", slope=1, intercept=0.2), 0.55)
    assert scorer.score("one.", [KeyPoint(text="K3")]).raw == 0.0
    empty = scorer.score("   ", [KeyPoint(text="K1")])
    assert (empty.raw, empty.score) == (0.0, 0.0)


def test_covered_threshold_is_inclusive():
    result = KeyPointScorer(VectorEmbedder(), Calibrator(), 0.8).score("two.", [KeyPoint(text="K2")])
    assert result.key_points[0].covered


def test_weighted_score():
    assert weighted_score([1.0, 0.0], [1, 3]) == 0.25


def test_scoring_and_adaptive_code_never_import_an_llm():
    files = [*(ROOT / "backend/app/scoring").glob("*.py"), *(ROOT / "backend/app/adaptive").glob("*.py"),
             ROOT / "backend/app/report/fit_score.py"]
    assert len(files) >= 6
    for path in files:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.startswith(("app.llm", "app.generation", "app.ingest", "anthropic")) for n in names), path


# ---- Calibration ----
def test_calibration_fit_apply_and_round_trip(tmp_path):
    raw, expert = [0.2, 0.4, 0.6, 0.8], [0.0, 0.3, 0.2, 1.0]
    for kind in ("isotonic", "linear"):
        model = Calibrator.fit(raw, expert, kind)
        curve = [model.apply(v) for v in np.linspace(0, 1, 50)]
        assert all(0 <= v <= 1 for v in curve) and curve == sorted(curve)
        model.save(tmp_path / "c.json")
        assert Calibrator.load(tmp_path / "c.json") == model
    assert Calibrator.load(tmp_path / "missing.json").kind == "identity"
    with pytest.raises(ValueError):
        Calibrator.fit([0.1, 0.2], [1, 5])


# ---- Report maths ----
def test_evidence_only_removes_the_prior():
    for p0 in (0.25, 0.75):
        p = p0
        for score in (0.2, 0.9):
            p = update_proficiency(p, score, 0.4)
        assert evidence_only(p, p0, 2, 0.4) == pytest.approx((0.24 * 0.2 + 0.4 * 0.9) / 0.64)
    assert evidence_only(0.5, 0.5, 0, 0.4) is None


def test_fit_score():
    assert fit_score([(1.0, 0.8), (0.5, 0.2)]) == pytest.approx(60.0)
    assert fit_score([]) is None


def test_demonstrated_tier_is_capped_by_hardest_question():
    assert demonstrated_tier(0.95, 1, 0.7, 0.35) == 1
    assert demonstrated_tier(0.70, 3, 0.7, 0.35) == 3
    assert demonstrated_tier(0.35, 3, 0.7, 0.35) == 1


@pytest.mark.parametrize("claimed, estimate, n, hardest, expected", [
    (None, 0.9, 3, 3, "not_claimed"), ("advanced", 0.9, 1, 3, "insufficient_evidence"),
    ("advanced", 0.9, 2, 3, "confirmed"), ("advanced", 0.5, 2, 3, "overstated"),
    ("beginner", 0.9, 2, 2, "understated"), ("advanced", 0.9, 2, 2, "insufficient_evidence")])
def test_verdict(claimed, estimate, n, hardest, expected):
    assert verdict(claimed, estimate, n, hardest, 0.7, 0.35, 2) == expected
