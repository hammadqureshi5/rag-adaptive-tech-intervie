import ast
import csv
import json

import numpy as np
import pytest
from scipy import stats as sps

from app.core.settings import ROOT, load_settings
from eval import eval_adaptive, eval_generation_score, stats
from eval.common import Results
from eval.eval_extraction import prf
from eval.eval_scoring import bm25, load, tfidf


# ---- Statistics ----
def test_metrics_and_class_limits():
    assert stats.mae([0, 1], [0.5, 1]) == 0.25
    assert stats.to_class([0.35, 0.3501, 0.6999, 0.70]).tolist() == [0, 1, 1, 2]
    assert stats.macro_f1([0.1, 0.5, 0.9], [0.2, 0.6, 0.8]) == 1.0
    assert np.isnan(stats.pearson([1, 2, 3], [5, 5, 5]))


def test_retrieval_metrics():
    rel = {"a": 2, "b": 1, "c": 0}
    assert stats.recall_at(["a", "x", "b"], rel, 1) == 0.5
    assert stats.recall_at(["a", "x", "b"], rel, 3) == 1.0
    assert stats.ndcg_at(["a", "b"], rel, 10) == pytest.approx(1.0)
    assert stats.ndcg_at(["b", "a"], rel, 10) == pytest.approx((1 + 3 / np.log2(3)) / (3 + 1 / np.log2(3)))


def test_holm():
    assert stats.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    adjusted = stats.holm([0.01, float("nan"), 0.5])
    assert adjusted[0] == pytest.approx(0.02) and np.isnan(adjusted[1]) and adjusted[2] == 0.5


def _correlated(rng, n, r12, r13, r23):
    return rng.multivariate_normal([0, 0, 0], [[1, r12, r13], [r12, 1, r23], [r13, r23, 1]], n).T


def test_williams_false_positive_rate_and_power():
    """No textbook value needed: under a true null, p < .05 must happen about 5% of the time."""
    rng = np.random.default_rng(0)

    def rejection_rate(r12, r13):
        hits = 0
        for _ in range(2000):
            y, a, b = _correlated(rng, 100, r12, r13, 0.6)
            r = np.corrcoef([y, a, b])
            hits += stats.williams_test(r[0, 1], r[0, 2], r[1, 2], 100)[1] < 0.05
        return hits / 2000

    assert 0.035 < rejection_rate(0.5, 0.5) < 0.065
    assert rejection_rate(0.7, 0.4) > 0.9


def test_williams_properties():
    t, p = stats.williams_test(0.7, 0.5, 0.6, 100)
    assert t > 0 and stats.williams_test(0.5, 0.7, 0.6, 100) == pytest.approx((-t, p))
    assert stats.williams_test(0.5, 0.5, 0.3, 50) == (0.0, 1.0)
    assert stats.williams_test(0.5, 0.5, 1.0, 50) == (0.0, 1.0)


def test_cluster_bootstrap_keeps_participants_whole():
    clusters = np.array(["a"] * 3 + ["b"] * 3 + ["c"] * 3)
    for sample in stats.cluster_samples(clusters, 50, 1):
        assert len(sample) == 9
        assert all(np.sum(sample == i) == np.sum(sample == i - i % 3) for i in range(9))


def test_cluster_interval_is_wider_than_naive_for_clustered_data():
    rng = np.random.default_rng(0)
    people = np.repeat(np.arange(20), 10)
    values = rng.normal(size=20)[people] + rng.normal(scale=0.1, size=200)
    width = lambda clusters: np.subtract(*reversed(stats.mean_ci(values, clusters, 1000, 0)[1:]))
    assert width(people) > 2 * width(np.arange(200))


def test_paired_tests():
    rng = np.random.default_rng(0)
    y = rng.uniform(size=200)
    good, bad = np.clip(y + rng.normal(0, 0.05, 200), 0, 1), rng.uniform(size=200)
    samples = stats.cluster_samples(range(200), 500, 0)
    assert stats.paired_bootstrap_p(stats.macro_f1, y, good, bad, samples) < 0.01
    assert stats.paired_bootstrap_p(stats.macro_f1, y, good, good, samples) == 1.0
    assert stats.wilcoxon_abs_errors(y, good, bad) == pytest.approx(sps.wilcoxon(abs(y - good), abs(y - bad)).pvalue)
    assert stats.wilcoxon_abs_errors(y, good, good) == 1.0


def test_weighted_kappa():
    assert stats.weighted_kappa([1, 2, 3, 1], [1, 2, 3, 1], [1, 2, 3]) == 1.0
    assert stats.weighted_kappa([1, 2, 3, 3], [1, 2, 2, 3], [1, 2, 3]) > stats.weighted_kappa([1, 2, 3, 3], [1, 2, 1, 3], [1, 2, 3])
    assert np.isnan(stats.weighted_kappa([2, 2], [2, 2], [1, 2, 3]))


# ---- Scoring data ----
HEADER = "participant_id,question_id,question,answer,reference_answers,key_points,split,expert_1,expert_2\n"


def write(path, *rows):
    path.write_text(HEADER + "\n".join(rows) + "\n", "utf-8")
    return path


def test_scoring_data_checks(tmp_path):
    path = tmp_path / "d.csv"
    rows, experts = load(write(path, "p1,q,Q,a,r1|r2,k1|k2,train,2,4", "p2,q,Q,a,r1,k1,test,5,"), 5)
    assert experts == ["expert_1", "expert_2"]
    assert rows[0]["truth"] == pytest.approx(0.6) and rows[1]["truth"] == 1.0
    for bad, message in [
        (["p1,q,Q,a,r,k,train,1,1", "p1,q,Q,a,r,k,test,1,1"], "not by participant"),
        (["p1,q,Q,a,r,k,train,1,1", ",q,Q,a,r,k,test,1,1"], "participant_id is empty"),
        (["p1,q,Q,a,r,k,train,4,1", "p2,q,Q,a,r,k,test,1,1"], "outside 0 to 1"),
        (["p1,q,Q,a,r,k,dev,1,1"], "split must be"),
        (["p1,q,Q,a,r,k,train,1,1"], "both train and test")]:
        with pytest.raises(SystemExit, match=message):
            load(write(path, *bad), 1)


def test_lexical_baselines_rank_sensibly_and_do_not_learn_from_test():
    row = lambda answer: {"answer": answer, "references": ["an index speeds up reads", "indexes help find rows"]}
    rows = [row("an index speeds up reads"), row("an index is something"), row("bananas are yellow"), row("indexes help find rows")]
    for scores in (bm25(rows), tfidf(rows, np.array([True] * 4))):
        assert scores[0] == pytest.approx(1.0) and scores[3] == pytest.approx(1.0)
        assert scores[0] > scores[1] > scores[2] == 0
    changed = [*rows[:2], row("completely different words here"), rows[3]]
    train = np.array([True, True, False, True])
    assert tfidf(rows, train)[:2] == pytest.approx(tfidf(changed, train)[:2])


# ---- Adaptive ----
def test_answers_until_stable():
    f = eval_adaptive.answers_until_stable
    assert f([(0.5, 0.52), (0.52, 0.53)], 0.05) == 2
    assert f([(0.5, 0.7), (0.7, 0.72), (0.72, 0.73)], 0.05) == 3
    assert f([(0.5, 0.52)], 0.05) is None and f([(0.5, 0.52), (0.52, 0.6)], 0.05) is None


def test_simulation_is_reproducible_and_respects_the_budget():
    settings = load_settings(env={})
    import random
    skills, ability = eval_adaptive.candidate(random.Random(1))
    runs = [eval_adaptive.simulate(skills, "mid", ability, "adaptive", settings, 7) for _ in range(2)]
    assert [s.p for s in runs[0]] == [s.p for s in runs[1]]
    assert sum(len(s.answers) for s in runs[0]) <= settings.planner.budgets["mid"]


# ---- Generation ratings ----
def test_generation_scoring_excludes_fallbacks(tmp_path):
    (tmp_path / "key.csv").write_text("item_id,pair,mode,source,target_tier\nQ1,1,hybrid,generated,2\nQ2,1,bank_only,bank,2\n"
                                      "Q3,1,generate_only,bank_fallback,2\nQ4,2,hybrid,generated,3\n", "utf-8")
    (tmp_path / "r.csv").write_text("item_id,rater,correctness,relevance,clarity,difficulty,factual_error\n"
                                    "Q1,A,5,4,4,2,0\nQ2,A,3,3,3,2,1\nQ3,A,1,1,1,1,1\nQ4,A,3,4,4,3,0\nQ1,B,4,4,4,2,0\n,,,,,,\n", "utf-8")
    run = lambda: eval_generation_score.main(["--ratings", str(tmp_path / "r.csv"), "--key", str(tmp_path / "key.csv"),
                                              "--out", str(tmp_path / "o"), "--bootstrap", "50"])
    run()
    summary = json.loads((tmp_path / "o" / "summary.json").read_text("utf-8"))
    rows = {r[0]: r for r in summary["tables"][0]["rows"]}
    assert set(rows) == {"hybrid", "bank_only"}
    assert rows["hybrid"][1:4] == [2, 3, 4.0] and rows["bank_only"][-2] == 100.0
    assert any("1 ratings of fallback" in n for n in summary["notes"])
    with (tmp_path / "r.csv").open("a") as f:
        f.write("Q1,A,1,1,1,1,1\n")
    with pytest.raises(SystemExit, match="twice"):
        run()


def test_prf():
    assert prf(3, 1, 1) == pytest.approx((0.75, 0.75, 0.75))
    assert prf(0, 0, 2) == (0.0, 0.0, 0.0)


# ---- Output ----
def test_tables_are_written_and_synthetic_data_is_marked(tmp_path):
    results = Results("x", tmp_path, 1, synthetic=True)
    results.table("t_one", "100% of A & B", ["Method", "MAE", "p MAE"], [["a_b", 0.12345, 0.0001], ["c", float("nan"), 0.04]])
    results.write()
    assert list(csv.reader((tmp_path / "t_one.csv").open()))[1:] == [["a_b", "0.1235", "0.0001"], ["c", "", "0.0400"]]
    tex = (tmp_path / "t_one.tex").read_text()
    assert r"a\_b & 0.123 & $<$0.001 \\" in tex and "c & -- & 0.040" in tex
    assert r"100\% of A \& B" in tex and "SYNTHETIC" in tex
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["synthetic"] is True and summary["tables"][0]["rows"][1][1] is None


def test_the_application_never_imports_the_evaluation_code():
    """The LLM judge lives in eval/ and must stay unreachable from the running system."""
    for path in (ROOT / "backend/app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.split(".")[0] == "eval" for n in names), path
