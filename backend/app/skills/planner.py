"""Question budget allocation and starting difficulty. Pure functions."""
from __future__ import annotations

from app.core.settings import PlannerSettings
from app.models.schemas import LEVEL_TO_TIER, InterviewPlan, MatchedSkill, SkillPlan


def allocate_budget(skills: list[MatchedSkill], total: int, max_per_skill: int) -> dict[str, int]:
    """Weight-proportional allocation with one guaranteed question per required skill.

    If there are more required skills than questions, the first `total` in JD order
    get one each and the rest get zero (reported as unassessed). Remaining questions
    go one at a time to the JD skill furthest below its ideal share. CV-only skills
    get one each, only if every JD skill has reached `max_per_skill`.
    """
    alloc = {s.key: 0 for s in skills}
    jd = [s for s in skills if s.weight > 0]
    left = total
    for skill in jd:
        if skill.requirement == "required" and left > 0:
            alloc[skill.key] = 1
            left -= 1
    total_weight = sum(s.weight for s in jd)
    while left > 0:
        open_skills = [s for s in jd if alloc[s.key] < max_per_skill]
        if not open_skills:
            break
        chosen = max(open_skills,
                     key=lambda s: round(total * s.weight / total_weight - alloc[s.key], 9))
        alloc[chosen.key] += 1
        left -= 1
    for skill in skills:
        if left > 0 and skill.requirement == "none":
            alloc[skill.key] = 1
            left -= 1
    return alloc


def starting_tier(skill: MatchedSkill, seniority: str, cfg: PlannerSettings) -> int:
    if skill.status == "missing":
        return 1
    wanted = (LEVEL_TO_TIER[skill.claimed_level] if skill.claimed_level
              else cfg.default_start_tier[seniority])
    return min(wanted, cfg.max_start_tier[seniority])


def build_plan(skills: list[MatchedSkill], seniority: str, cfg: PlannerSettings) -> InterviewPlan:
    total = cfg.budgets[seniority]
    alloc = allocate_budget(skills, total, cfg.max_questions_per_skill)
    planned = []
    for skill in skills:
        tier = starting_tier(skill, seniority, cfg)
        planned.append(SkillPlan(**skill.model_dump(), budget=alloc[skill.key], start_tier=tier,
                                 p0=cfg.p0_by_tier[tier]))
    return InterviewPlan(seniority=seniority, total_budget=total, skills=planned)
