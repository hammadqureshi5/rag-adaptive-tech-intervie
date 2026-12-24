"""Feedback text for the report. Its output is text only and feeds no number."""
from __future__ import annotations

from app.llm.base import LLMCallError, LLMClient, LLMOutputError, render_prompt, wrap_data
from app.models.schemas import FeedbackItem, FeedbackText, SkillState
from app.retrieval.retriever import Retriever


def _missed(state: SkillState) -> list[str]:
    return list(dict.fromkeys(k.text for a in state.answers for k in a.result.key_points if not k.covered))


def _template(weak: list[SkillState]) -> FeedbackText:
    return FeedbackText(
        summary="These are the topics from your interview that are worth reviewing.",
        items=[FeedbackItem(skill=s.plan.display, feedback="Points to review: " + " ".join(_missed(s)[:3]))
               for s in weak])


def write_feedback(weak: list[SkillState], retriever: Retriever, llm: LLMClient,
                   log=None) -> tuple[FeedbackText, str]:
    """Returns (feedback, "llm" | "template"). Candidate answers are not sent to the LLM."""
    if not weak:
        return FeedbackText(summary="No weak areas were identified in the skills assessed.", items=[]), "template"
    blocks = []
    for state in weak:
        lines = [f"### Skill: {state.plan.display}"]
        lines += [f"- Question: {a.question.text}" for a in state.answers]
        lines += [f"- Missed: {text}" for text in _missed(state)]
        lines += [wrap_data("passage", h.item.text, id=h.item.id, title=h.item.title)
                  for h in retriever.passages(state.plan, log)[:2]]
        blocks.append("\n".join(lines))
    try:
        result = llm.generate_json(render_prompt("feedback", skills="\n\n".join(blocks)), FeedbackText, log)
        return result.data, "llm"
    except (LLMOutputError, LLMCallError) as exc:
        if log:
            log.emit("feedback_fallback", reason=f"{type(exc).__name__}: {exc}")
        return _template(weak), "template"
