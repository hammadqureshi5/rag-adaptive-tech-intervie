"""Turns final skill states into the report. All numbers are fixed before feedback is written."""
from __future__ import annotations

from app.core.settings import Settings
from app.generation.feedback_gen import write_feedback
from app.models.schemas import LEVEL_TO_TIER, Report, SkillReport, SkillState
from app.report.fit_score import demonstrated_tier, evidence_only, fit_score, verdict

_LEVELS = {tier: level for level, tier in LEVEL_TO_TIER.items()}


def skill_report(state: SkillState, cfg: Settings) -> SkillReport:
    a, plan, n = cfg.adaptive, state.plan, len(state.answers)
    estimate = evidence_only(state.p, plan.p0, n, a.alpha)
    hardest = max((r.question.tier for r in state.answers), default=0)
    enough = n >= cfg.report.min_answers_for_verdict
    shown = _LEVELS[demonstrated_tier(estimate, hardest, a.tau_high, a.tau_low)] if enough else None
    return SkillReport(
        key=plan.key, display=plan.display, status=plan.status, requirement=plan.requirement,
        weight=plan.weight, p0=plan.p0, p_final=state.p, evidence_estimate=estimate,
        final_tier=state.tier, questions=n,
        mean_score=sum(r.result.score for r in state.answers) / n if n else None,
        claimed_level=plan.claimed_level, demonstrated_level=shown,
        verdict=verdict(plan.claimed_level, estimate, n, hardest, a.tau_high, a.tau_low,
                        cfg.report.min_answers_for_verdict))


def build_report(session_id: str, title: str, seniority: str, states: list[SkillState],
                 stop_reason: str, calibrated: bool, cfg: Settings, retriever, llm, log=None) -> Report:
    """Skills with no answers are left out of the fit score; coverage says how much was assessed."""
    skills = [skill_report(s, cfg) for s in states]
    jd = [s for s in skills if s.weight > 0]
    assessed = [s for s in jd if s.questions > 0]
    by_evidence = fit_score([(s.weight, s.evidence_estimate) for s in assessed])
    by_p = fit_score([(s.weight, s.p_final) for s in assessed])
    headline = cfg.report.headline_estimate
    numbers = dict(
        session_id=session_id, title=title, seniority=seniority,
        required_level=cfg.report.required_level[seniority],
        fit_score=by_evidence if headline == "evidence_only" else by_p, fit_estimate=headline,
        fit_score_evidence_only=by_evidence, fit_score_p_t=by_p,
        jd_weight_coverage=sum(s.weight for s in assessed) / sum(s.weight for s in jd) if jd else 0.0,
        calibrated=calibrated, stop_reason=stop_reason, skills=skills)
    if log:
        log.emit("report_numbers", **{**numbers, "skills": [s.model_dump() for s in skills]})
    # Feedback follows the answers themselves: P can be low after one good answer to a missing skill.
    weak = [state for state, s in zip(states, skills)
            if s.weight > 0 and s.questions and s.evidence_estimate < cfg.report.weak_skill_threshold]
    feedback, source = write_feedback(weak, retriever, llm, log)
    return Report(**numbers, feedback=feedback, feedback_source=source)
