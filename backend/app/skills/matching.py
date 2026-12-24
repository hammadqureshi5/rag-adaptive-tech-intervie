"""CV-to-JD skill matching."""
from __future__ import annotations

from app.models.schemas import LEVEL_TO_TIER, CVProfile, JDProfile, MatchedSkill, NormalisedSkill
from app.skills.taxonomy import Taxonomy


def match_skills(cv: CVProfile, jd: JDProfile, taxonomy: Taxonomy, weight_required: float,
                 weight_preferred: float, log=None) -> list[MatchedSkill]:
    """Required skills first, then preferred, then CV-only, each in source order.

    A skill listed as both required and preferred counts once, as required.
    Repeated CV mentions merge: highest claimed level, longest evidence.
    """
    def norm(name: str, origin: str) -> NormalisedSkill:
        result = taxonomy.normalise(name)
        if log:
            log.emit("skill_normalised", origin=origin, raw=name, result=result)
        return result

    cv_skills: dict[str, dict] = {}
    for skill in cv.skills:
        n = norm(skill.name, "cv")
        entry = cv_skills.setdefault(n.key, {"n": n, "level": None, "evidence": ""})
        if skill.claimed_level and LEVEL_TO_TIER[skill.claimed_level] > LEVEL_TO_TIER.get(entry["level"], 0):
            entry["level"] = skill.claimed_level
        if len(skill.evidence) > len(entry["evidence"]):
            entry["evidence"] = skill.evidence

    result: dict[str, MatchedSkill] = {}
    for requirement, weight, items in (("required", weight_required, jd.required_skills),
                                       ("preferred", weight_preferred, jd.preferred_skills)):
        for item in items:
            n = norm(item.name, "jd")
            if n.key in result:
                continue
            claim = cv_skills.get(n.key)
            result[n.key] = MatchedSkill(
                key=n.key, display=n.display, known=n.known,
                status="matched" if claim else "missing", requirement=requirement, weight=weight,
                claimed_level=claim["level"] if claim else None,
                cv_evidence=claim["evidence"] if claim else "", jd_context=item.context)
    for key, claim in cv_skills.items():
        if key not in result:
            n = claim["n"]
            result[key] = MatchedSkill(
                key=key, display=n.display, known=n.known, status="cv_only", requirement="none",
                weight=0.0, claimed_level=claim["level"], cv_evidence=claim["evidence"])
    return list(result.values())
