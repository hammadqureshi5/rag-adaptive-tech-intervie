"""When to end the interview. Pure functions."""
from __future__ import annotations

from app.models.schemas import SkillState


def is_stable(state: SkillState, epsilon: float, min_answers: int) -> bool:
    """>= min_answers answers and |dP| < epsilon for EACH of the last two answers."""
    if len(state.answers) < max(2, min_answers):
        return False
    return all(abs(a.p_after - a.p_before) < epsilon for a in state.answers[-2:])


def stop_reason(states: list[SkillState], elapsed_s: float, epsilon: float,
                min_answers: int, session_limit_s: float) -> str | None:
    if elapsed_s >= session_limit_s:
        return "time_limit"
    if not any(s.remaining > 0 for s in states):
        return "budget_used"
    required = [s for s in states if s.plan.requirement == "required" and s.budget > 0]
    if required and all(is_stable(s, epsilon, min_answers) for s in required):
        return "estimates_stable"
    return None
