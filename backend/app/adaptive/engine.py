"""Per-skill proficiency and tier updates (paper: P_t recurrence and thresholds)."""
MIN_TIER, MAX_TIER = 1, 3


def update_proficiency(p_prev: float, score: float, alpha: float) -> float:
    """P_t = (1 - alpha) * P_{t-1} + alpha * S_t.

    Rounded to 10 decimals so binary floating-point noise cannot flip the
    inclusive threshold comparisons in `next_tier`.
    """
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"score must be in [0, 1], got {score}")
    return round((1.0 - alpha) * p_prev + alpha * score, 10)


def next_tier(p: float, tier: int, tau_high: float, tau_low: float) -> int:
    """Up one tier if P >= tau_high, down one if P <= tau_low. Both inclusive."""
    if p >= tau_high:
        return min(MAX_TIER, tier + 1)
    if p <= tau_low:
        return max(MIN_TIER, tier - 1)
    return tier
