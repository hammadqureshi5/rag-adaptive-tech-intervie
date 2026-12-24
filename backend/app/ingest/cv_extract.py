"""Anonymised CV text -> CVProfile."""
from __future__ import annotations

from app.ingest.anonymiser import find_structured_pii
from app.llm.base import LLMClient, LLMOutputError, render_prompt, wrap_data
from app.models.schemas import CVProfile, CVSkill
from app.skills.taxonomy import Taxonomy


class PIIDetectedError(RuntimeError):
    """The anonymised text still contains identifiers, so it was not sent to the LLM."""


def extract_cv(anonymised: str, llm: LLMClient, taxonomy: Taxonomy, log=None) -> CVProfile:
    """Unusable LLM output falls back to a taxonomy keyword scan (logged).

    LLMCallError propagates: an unreachable model is a setup fault, not a CV fault.
    """
    residual = find_structured_pii(anonymised, taxonomy.terms)
    if residual:
        if log:
            log.emit("pii_gate_blocked", kinds=residual)
        raise PIIDetectedError(f"identifiers remain after anonymisation: {', '.join(residual)}")
    prompt = render_prompt("cv_extraction", cv=wrap_data("cv_data", anonymised))
    try:
        return llm.generate_json(prompt, CVProfile, log).data
    except LLMOutputError as exc:
        if log:
            log.emit("extraction_fallback", stage="cv", reason=str(exc))
        return CVProfile(skills=[CVSkill(name=taxonomy.display(key), evidence=line[:300])
                                 for key, line in taxonomy.scan(anonymised)])
