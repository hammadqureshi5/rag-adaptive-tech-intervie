"""Job-fit score, prior-free estimate and claim verdicts. Pure functions."""
from __future__ import annotations

from app.models.schemas import LEVEL_TO_TIER


def evidence_only(p_final: float, p0: float, n: int, alpha: float) -> float | None:
    """Remove the prior from P_n: (P_n - (1-a)^n * P0) / (1 - (1-a)^n).

    This is the recency-weighted mean of the answer scores, so the value of P0
    (set by the CV claim) cancels out. None when nothing was asked.

    The claim still matters indirectly: it sets the starting tier, and harder questions
    earn lower scores. For the same person this estimate FALLS as the claim rises.
    """
    if n == 0:
        return None
    prior_mass = (1.0 - alpha) ** n
    value = (p_final - prior_mass * p0) / (1.0 - prior_mass)
    return min(1.0, max(0.0, round(value, 8)))


def fit_score(weighted: list[tuple[float, float]]) -> float | None:
    """100 * sum(w * P) / sum(w) over (weight, estimate) pairs."""
    total = sum(w for w, _ in weighted)
    if total <= 0:
        return None
    return 100.0 * sum(w * p for w, p in weighted) / total


def demonstrated_tier(estimate: float, max_tier_asked: int, tau_high: float,
                      tau_low: float) -> int:
    """Score band capped by the hardest tier asked: easy questions cannot show mastery."""
    band = 3 if estimate >= tau_high else 1 if estimate <= tau_low else 2
    return min(band, max_tier_asked)


def verdict(claimed_level: str | None, estimate: float | None, n: int, max_tier_asked: int,
            tau_high: float, tau_low: float, min_answers: int) -> str:
    if claimed_level is None:
        return "not_claimed"
    if n < min_answers or estimate is None:
        return "insufficient_evidence"
    claimed = LEVEL_TO_TIER[claimed_level]
    shown = demonstrated_tier(estimate, max_tier_asked, tau_high, tau_low)
    if shown > claimed:
        return "understated"
    if shown == claimed:
        return "confirmed"
    if estimate >= tau_high and max_tier_asked < claimed:
        return "insufficient_evidence"  # did well, but the claimed tier was never tested
    return "overstated"
