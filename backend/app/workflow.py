"""Background steps that move a job or an interview from one status to the next.

Each step loads the row, does its work under the session's lock and saves a snapshot,
so an interview survives page refreshes and server restarts.
"""
from __future__ import annotations

import logging

from sqlmodel import select

from app.core.db import GeneratedRow, InterviewRow, Job, now
from app.core.runtime import Runtime
from app.core.settings import Settings
from app.ingest.anonymiser import AnonymisedText, anonymise
from app.ingest.cv_extract import PIIDetectedError
from app.ingest.cv_parser import CVParseError, parse_cv
from app.ingest.jd_extract import extract_jd
from app.llm.base import LLMCallError
from app.models.schemas import InterviewQuestion, JDProfile, SessionSnapshot
from app.pipeline import InterviewSession

logger = logging.getLogger("interview")
UNEXPECTED = "Something went wrong on our side. Please try again."
LLM_DOWN = "The language model could not be reached. Please try again in a few minutes."


def update(rt: Runtime, session_id: str, **values) -> None:
    with rt.db() as db:
        row = db.get(InterviewRow, session_id)
        if row:
            for name, value in values.items():
                setattr(row, name, value)
            db.add(row)
            db.commit()


def load(rt: Runtime, session_id: str) -> InterviewRow:
    with rt.db() as db:
        row = db.get(InterviewRow, session_id)
    if row is None:
        raise LookupError(session_id)
    return row


# ---- Jobs ----
def process_job(rt: Runtime, job_id: str) -> None:
    with rt.db() as db:
        job = db.get(Job, job_id)
        try:
            services = rt.current
            profile = extract_jd(job.title, job.description, services.llm, services.taxonomy,
                                 rt.session_log(f"job-{job.id}"))
            job.profile, job.status, job.error = profile.model_dump(), "ready", None
        except LLMCallError as exc:
            logger.warning("job %s: %s", job_id, exc)
            job.status, job.error = "failed", LLM_DOWN
        except Exception:
            logger.exception("job %s failed", job_id)
            job.status, job.error = "failed", UNEXPECTED
        db.add(job)
        db.commit()


# ---- CV processing ----
def ingest(rt: Runtime, session_id: str, data: bytes, filename: str) -> None:
    """Read and redact. Stops at 'review' so the candidate can check before any LLM call."""
    try:
        text = parse_cv(data, filename)
        if len(text) > rt.settings.uploads.max_characters:
            raise CVParseError("This CV is too long. Please upload a shorter version.")
        update(rt, session_id, step="anonymising")
        services = rt.current
        result = anonymise(text, services.ner, services.taxonomy.terms)
        update(rt, session_id, status="review", step="review", cv_text=result.text, redactions=result.counts)
    except CVParseError as exc:
        update(rt, session_id, status="failed", error=str(exc))
    except Exception:
        logger.exception("interview %s: ingest failed", session_id)
        update(rt, session_id, status="failed", error=UNEXPECTED)


def redact_more(rt: Runtime, row: InterviewRow, names: list[str]) -> AnonymisedText:
    """Apply the extra words a candidate asked to hide."""
    result = anonymise(row.cv_text, None, rt.current.taxonomy.terms, names)
    counts = dict(row.redactions or {})
    for tag, count in result.counts.items():
        counts[tag] = counts.get(tag, 0) + count
    return AnonymisedText(result.text, counts)


def prepare(rt: Runtime, session_id: str) -> None:
    """Extract skills and build the plan. A model outage returns to 'review' for a retry."""
    with rt.session_lock(session_id):
        try:
            row = load(rt, session_id)
            with rt.db() as db:
                job = db.get(Job, row.job_id)
            settings, digest = rt.settings, rt.pin_knowledge()
            session = InterviewSession(rt.services_for(settings, digest), session_id, rt.session_log(session_id))
            session.prepare(AnonymisedText(row.cv_text, row.redactions), job.title, job.description,
                            JDProfile.model_validate(row.jd),
                            on_step=lambda step: update(rt, session_id, step=step))
            update(rt, session_id, status="ready", step="ready", error=None, knowledge=digest,
                   settings=settings.model_dump(mode="json"), snapshot=session.snapshot().model_dump(mode="json"))
        except LLMCallError as exc:
            logger.warning("interview %s: %s", session_id, exc)
            update(rt, session_id, status="review", step="review", error=LLM_DOWN)
        except PIIDetectedError as exc:
            update(rt, session_id, status="failed", error="Some contact details could not be removed. Please upload "
                   f"a version of your CV without them ({exc}).")
        except Exception:
            logger.exception("interview %s: preparation failed", session_id)
            update(rt, session_id, status="failed", error=UNEXPECTED)


# ---- Interview ----
def open_session(rt: Runtime, row: InterviewRow) -> InterviewSession:
    snapshot = SessionSnapshot.model_validate(row.snapshot)
    services = rt.services_for(Settings.model_validate(row.settings), row.knowledge)
    return InterviewSession.resume(services, row.id, snapshot, rt.session_log(row.id, keep=snapshot.events))


def save(rt: Runtime, session: InterviewSession, **values) -> None:
    update(rt, session.id, snapshot=session.snapshot().model_dump(mode="json"),
           answered=sum(len(s.answers) for s in session.states), **values)


def _store_generated(rt: Runtime, session_id: str, question: InterviewQuestion) -> None:
    with rt.db() as db:
        db.merge(GeneratedRow(id=question.id, interview_id=session_id, skill=question.skill, tier=question.tier,
                              payload=question.model_dump(mode="json")))
        db.commit()


def advance(rt: Runtime, session_id: str) -> None:
    """Prepare the next question, or finish. Runs in the background: generation can be slow."""
    with rt.session_lock(session_id):
        try:
            row = load(rt, session_id)
            if row.status not in ("interviewing", "reporting"):
                return
            session = open_session(rt, row)
            if session.current:
                return  # already prepared; saving again would wipe the draft
            question = session.next_question(show=False)
            if question:
                if question.source == "generated":
                    _store_generated(rt, session_id, question)
                save(rt, session, draft="")
                return
            save(rt, session, status="reporting", step="reporting", draft="")
            report = session.report()
            save(rt, session, status="completed", step="completed", report=report.model_dump(mode="json"),
                 fit_score=report.fit_score, completed_at=now())
        except Exception:
            logger.exception("interview %s: could not advance", session_id)
            update(rt, session_id, status="failed", error=UNEXPECTED)


def recover(rt: Runtime) -> None:
    """After a restart, continue or close steps that were interrupted."""
    with rt.db() as db:
        rows = db.exec(select(InterviewRow).where(
            InterviewRow.status.in_(["processing", "interviewing", "reporting"]))).all()
        jobs = db.exec(select(Job).where(Job.status == "processing")).all()
    for job in jobs:
        process_job(rt, job.id)
    for row in rows:
        if row.status == "processing" and row.cv_text:
            prepare(rt, row.id)
        elif row.status == "processing":  # the uploaded file was only ever in memory
            update(rt, row.id, status="failed", error="The upload was interrupted. Please upload your CV again.")
        elif row.status == "reporting" or not row.snapshot["current"]:
            advance(rt, row.id)
