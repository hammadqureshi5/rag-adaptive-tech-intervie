"""Next-skill selection. Pure functions."""
from __future__ import annotations

from app.models.schemas import LEVEL_TO_TIER, SkillState


def claim_confirmed(state: SkillState, tau_high: float) -> bool:
    """True once any answer at or above the claimed tier scored >= tau_high."""
    claimed = state.plan.claimed_level
    if claimed is None:
        return True  # there is no claim to confirm
    return any(a.question.tier >= LEVEL_TO_TIER[claimed] and a.result.score >= tau_high
               for a in state.answers)


def priority(weight: float, n_answers: int, unconfirmed_claim: bool, bonus: float) -> float:
    """JD weight x uncertainty, where uncertainty = 1/(1+n) + bonus if the claim is unconfirmed."""
    return weight * (1.0 / (1 + n_answers) + (bonus if unconfirmed_claim else 0.0))


def state_priority(state: SkillState, tau_high: float, bonus: float) -> float:
    unconfirmed = state.plan.status == "matched" and not claim_confirmed(state, tau_high)
    return priority(state.plan.weight, len(state.answers), unconfirmed, bonus)


def select_next(states: list[SkillState], tau_high: float, bonus: float) -> SkillState | None:
    """Highest priority among skills with budget left; ties keep plan (JD) order."""
    open_states = [s for s in states if s.remaining > 0]
    if not open_states:
        return None
    return max(open_states, key=lambda s: state_priority(s, tau_high, bonus))
