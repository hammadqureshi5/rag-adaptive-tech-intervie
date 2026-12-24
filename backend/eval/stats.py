"""Metrics, confidence intervals and significance tests used by the evaluation scripts.

Responses from one participant are not independent, so bootstraps resample whole
CLUSTERS (participants), not single responses.
"""
from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
from scipy import stats as sps
from sklearn.metrics import cohen_kappa_score

LOW, HIGH = 0.35, 0.70


# ---- Metrics ----
def mae(truth, pred) -> float:
    return float(np.mean(np.abs(np.asarray(truth) - np.asarray(pred))))


def _constant(*arrays) -> bool:
    return any(len(a) < 3 or np.ptp(a) == 0 for a in arrays)


def pearson(truth, pred) -> float:
    return float("nan") if _constant(truth, pred) else float(np.corrcoef(truth, pred)[0, 1])


def spearman(truth, pred) -> float:
    return float("nan") if _constant(truth, pred) else float(sps.spearmanr(truth, pred).statistic)


def to_class(scores) -> np.ndarray:
    """0 = weak (<= 0.35), 1 = partial, 2 = strong (>= 0.70). Same inclusive cut-offs as the tier rule."""
    s = np.asarray(scores, dtype=float)
    return np.where(s >= HIGH, 2, np.where(s <= LOW, 0, 1))


def macro_f1(truth, pred) -> float:
    """Same as sklearn's f1_score(labels=[0, 1, 2], average="macro", zero_division=0), but fast enough to bootstrap."""
    counts = np.bincount(3 * to_class(truth) + to_class(pred), minlength=9).reshape(3, 3)
    size = counts.sum(axis=0) + counts.sum(axis=1)
    return float(np.mean(2 * np.diag(counts) / np.maximum(size, 1)))


def weighted_kappa(a, b, labels: Sequence[int]) -> float:
    """Quadratic-weighted Cohen's kappa. NaN if both raters used one identical value throughout."""
    if len(a) == 0 or (len(set(a)) == 1 and set(a) == set(b)):
        return float("nan")
    return float(cohen_kappa_score(a, b, labels=list(labels), weights="quadratic"))


def recall_at(ranked: list[str], relevance: dict[str, float], k: int) -> float:
    relevant = {d for d, r in relevance.items() if r > 0}
    return len(relevant & set(ranked[:k])) / len(relevant) if relevant else float("nan")


def ndcg_at(ranked: list[str], relevance: dict[str, float], k: int) -> float:
    """Gain 2^rel - 1, discount log2(rank + 1)."""
    gain = lambda rels: sum((2 ** r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))
    ideal = gain(sorted(relevance.values(), reverse=True))
    return gain([relevance.get(d, 0) for d in ranked]) / ideal if ideal else float("nan")


# ---- Bootstrap ----
def cluster_samples(clusters: Sequence, n: int, seed: int) -> list[np.ndarray]:
    """n row-index arrays, each made by drawing clusters with replacement."""
    rng = np.random.default_rng(seed)
    clusters = np.asarray(clusters)
    members = [np.flatnonzero(clusters == c) for c in dict.fromkeys(clusters.tolist())]
    return [np.concatenate([members[i] for i in rng.integers(0, len(members), len(members))]) for _ in range(n)]


def interval(values) -> tuple[float, float]:
    """95% percentile interval, ignoring resamples where the metric was undefined."""
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return float("nan"), float("nan")
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)


def bootstrap_ci(metric: Callable, columns: Sequence[np.ndarray], samples: list[np.ndarray]) -> tuple[float, float]:
    columns = [np.asarray(c) for c in columns]
    return interval([metric(*(c[s] for c in columns)) for s in samples])


def mean_ci(values, clusters, n: int, seed: int) -> tuple[float, float, float]:
    values = np.asarray(values, dtype=float)
    low, high = bootstrap_ci(lambda v: float(np.mean(v)), [values], cluster_samples(clusters, n, seed))
    return float(np.mean(values)), low, high


def paired_bootstrap_p(metric: Callable, truth, ours, other, samples: list[np.ndarray]) -> float:
    """Two-sided p for metric(ours) - metric(other) = 0, from the resampled differences."""
    truth, ours, other = map(np.asarray, (truth, ours, other))
    diffs = np.array([metric(truth[s], ours[s]) - metric(truth[s], other[s]) for s in samples])
    n = len(diffs)
    return float(min(1.0, 2 * min((np.sum(diffs <= 0) + 1) / (n + 1), (np.sum(diffs >= 0) + 1) / (n + 1))))


# ---- Significance ----
def wilcoxon_abs_errors(truth, ours, other) -> float:
    """Paired Wilcoxon signed-rank test on absolute errors, two-sided."""
    a = np.abs(np.asarray(truth) - np.asarray(ours))
    b = np.abs(np.asarray(truth) - np.asarray(other))
    return 1.0 if np.allclose(a, b) else float(sps.wilcoxon(a, b).pvalue)


def williams_test(r12: float, r13: float, r23: float, n: int) -> tuple[float, float]:
    """Williams' t for two dependent correlations sharing variable 1 (the expert score).

    r12 = corr(expert, ours), r13 = corr(expert, other), r23 = corr(ours, other).
    Returns (t with n - 3 degrees of freedom, two-sided p).
    """
    if n <= 3 or any(math.isnan(r) for r in (r12, r13, r23)):
        return float("nan"), float("nan")
    if r23 >= 1 - 1e-12:
        return 0.0, 1.0
    det = 1 - r12**2 - r13**2 - r23**2 + 2 * r12 * r13 * r23
    mean = (r12 + r13) / 2
    spread = 2 * det * (n - 1) / (n - 3) + mean**2 * (1 - r23) ** 3
    if spread <= 0:
        return float("nan"), float("nan")
    t = (r12 - r13) * math.sqrt((n - 1) * (1 + r23) / spread)
    return t, float(2 * sps.t.sf(abs(t), n - 3))


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values in the original order. NaNs stay NaN and are not counted."""
    p = np.asarray(p_values, dtype=float)
    adjusted = np.full(len(p), np.nan)
    valid = np.flatnonzero(~np.isnan(p))
    running = 0.0
    for rank, i in enumerate(valid[np.argsort(p[valid], kind="stable")]):
        running = max(running, min(1.0, (len(valid) - rank) * p[i]))
        adjusted[i] = running
    return adjusted.tolist()
