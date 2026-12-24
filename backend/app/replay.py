"""Re-run a finished session from its log and compare every event.

Retrieval, scoring, P_t, tiers, selection, stopping and the report are recomputed.
LLM replies are taken from the log, because a live model may answer differently.
"""
from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel

from app.core.logging import EventLog
from app.core.settings import Settings
from app.ingest.anonymiser import AnonymisedText
from app.llm.base import LLMCallError, LLMClient, LLMOutputError, Prompt, RawCompletion
from app.models.schemas import JDProfile
from app.pipeline import InterviewSession, Services

TOLERANCE = 1e-6  # floating-point noise from different embedding batch sizes
VOLATILE = {"latency_s", "versions"}
ENDED_BY_RULE = {"budget_used", "estimates_stable", "time_limit"}


class ReplayError(RuntimeError):
    pass


class ReplayResult(BaseModel):
    matches: bool
    events_original: int
    events_replayed: int
    max_numeric_difference: float
    differences: list[str]
    version_changes: dict[str, list[str | None]]


class LoggedLLM(LLMClient):
    """Returns the logged replies in order. A changed prompt shows up as a hash difference."""

    def __init__(self, calls: list[dict]):
        self._calls = list(calls)

    def _complete(self, prompt: Prompt, schema: type[BaseModel]) -> RawCompletion:
        if not self._calls:
            raise ReplayError(f"the replay made an extra LLM call ({prompt.task})")
        call = self._calls.pop(0)
        if call["raw_output"] is None:
            kind, _, message = (call["error"] or "").partition(": ")
            raise (LLMOutputError if kind == "LLMOutputError" else LLMCallError)(message)
        return RawCompletion(call["raw_output"], call["model"], call["input_tokens"], call["output_tokens"])


def _compare(a: Any, b: Any, path: str, found: list[str]) -> float:
    if isinstance(a, dict) and isinstance(b, dict):
        if ".settings" in path or path.endswith("session_config"):
            b = {k: v for k, v in b.items() if k in a}  # settings added since the session ran
        return max((_compare(a.get(k), b.get(k), f"{path}.{k}", found)
                    for k in sorted(a.keys() | b.keys()) if k not in VOLATILE), default=0.0)
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return max((_compare(x, y, f"{path}[{i}]", found) for i, (x, y) in enumerate(zip(a, b))), default=0.0)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        gap = abs(a - b)
        if gap > TOLERANCE:
            found.append(f"{path}: {a} -> {b}")
        return gap
    if a != b:
        found.append(f"{path}: {str(a)[:80]!r} -> {str(b)[:80]!r}")
    return 0.0


def replay(events: list[dict], services_for: Callable[[Settings, str, LLMClient], Services]) -> ReplayResult:
    def of(name: str) -> list[dict]:
        return [e["data"] for e in events if e["event"] == name]

    if not of("report"):
        raise ReplayError("only a completed session can be replayed")
    config, given, ended = of("session_config")[0], of("session_input")[0], of("interview_ended")[0]
    services = services_for(Settings.model_validate(config["settings"]), config["knowledge"],
                            LoggedLLM(of("llm_call")))
    # The session reads its clock exactly when a question is shown and when it is answered.
    times = iter([e["data"].get("at", e["data"].get("submitted_at")) for e in events
                  if e["event"] in ("question_shown", "answer_scored")])
    log = EventLog(events[0]["session_id"], clock=lambda: 0.0)
    session = InterviewSession(services, log.session_id, log, lambda: next(times))
    jd = JDProfile.model_validate(given["jd"]) if given["jd"] else None
    found: list[str] = []
    try:
        session.prepare(AnonymisedText(given["cv_anonymised"], given["redactions"]), given["title"],
                        given["description"], jd)
        shown = {q["id"] for q in of("question_shown")}
        answers = {a["question_id"]: a["answer"] for a in of("answer_scored")}
        for original in of("question_asked"):
            question = session.next_question(show=False)
            if question is None or question.id != original["id"]:
                raise ReplayError(f"asked {question.id if question else 'nothing'} instead of {original['id']}")
            if question.id in shown:
                session.mark_shown()
            if question.id in answers:
                session.submit_answer(answers[question.id])
        if ended["reason"] in ENDED_BY_RULE:
            session.next_question(show=False)
        else:
            session.end(ended["reason"])
        session.report()
    except (ReplayError, StopIteration, RuntimeError) as exc:
        found.append(f"replay stopped: {exc}")
    largest = 0.0
    for a, b in zip(events, log.events):
        if a["event"] != b["event"]:
            found.append(f"event {a['seq']}: {a['event']} -> {b['event']}")
            break
        largest = max(largest, _compare(a["data"], b["data"], f"event {a['seq']} {a['event']}", found))
    if len(events) != len(log.events):
        found.append(f"event count: {len(events)} -> {len(log.events)}")
    then, today = config["versions"], log.of("session_config")[0]["versions"]
    return ReplayResult(
        matches=not found, events_original=len(events), events_replayed=len(log.events),
        max_numeric_difference=largest, differences=found[:50],
        version_changes={k: [then.get(k), today.get(k)] for k in today if then.get(k) != today.get(k)})
