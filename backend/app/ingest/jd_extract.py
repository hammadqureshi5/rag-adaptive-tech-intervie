"""Job title + JD -> JDProfile, with a rule-based seniority override."""
from __future__ import annotations

import re

from app.llm.base import LLMClient, LLMOutputError, render_prompt, wrap_data
from app.models.schemas import JDProfile, JDSkill
from app.skills.taxonomy import Taxonomy

# Checked in order, so "Lead Senior Engineer" is lead and "Senior Intern Mentor" is senior.
SENIORITY_RULES = [
    ("lead", r"\b(lead|staff|principal|head)\b"),
    ("senior", r"\b(senior|sr)\b"),
    ("intern", r"\b(intern|internship|trainee)\b"),
    ("junior", r"\b(junior|jr|graduate|entry[- ]level)\b"),
    ("mid", r"\b(mid|mid[- ]level|intermediate)\b"),
]


def seniority_from_title(title: str) -> str | None:
    for level, pattern in SENIORITY_RULES:
        if re.search(pattern, title, re.I):
            return level
    return None


def extract_jd(title: str, description: str, llm: LLMClient, taxonomy: Taxonomy, log=None) -> JDProfile:
    prompt = render_prompt("jd_extraction", title=wrap_data("job_title", title),
                           jd=wrap_data("jd_data", description))
    try:
        profile = llm.generate_json(prompt, JDProfile, log).data
    except LLMOutputError as exc:
        if log:
            log.emit("extraction_fallback", stage="jd", reason=str(exc))
        profile = JDProfile(title=title, seniority="mid", required_skills=[
            JDSkill(name=taxonomy.display(key), context=line) for key, line in taxonomy.scan(description)])
    rule = seniority_from_title(title)
    if rule and rule != profile.seniority:
        if log:
            log.emit("seniority_disagreement", title=title, llm=profile.seniority, rule=rule, used=rule)
        profile = profile.model_copy(update={"seniority": rule})
    return profile.model_copy(update={"title": title})
