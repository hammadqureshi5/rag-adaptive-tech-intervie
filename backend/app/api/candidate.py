"""Candidate endpoints. The secret token in the URL is the only credential.

Responses never include tiers, key points, question source or (by default) scores.
"""
from __future__ import annotations

import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import select

from app import workflow
from app.api.deps import RuntimeDep
from app.api.uploads import read_upload
from app.core.db import InterviewRow, Job, SurveyRow, now
from app.core.runtime import cv_cipher
from app.core.settings import Settings
from app.models.schemas import JDProfile, SessionSnapshot

router = APIRouter(prefix="/api", tags=["candidate"])
MAX_ANSWER = 20000


class Confirm(BaseModel):
    hide: list[Annotated[str, Field(min_length=2, max_length=100)]] = Field(default=[], max_length=20)


Rating = Annotated[int, Field(ge=1, le=5)]
SurveyItem = Literal["job_relevance", "cv_relevance", "clarity", "difficulty", "fairness"]


class Survey(BaseModel):
    """1 = strongly disagree, 5 = strongly agree. Unanswered items are left out."""
    ratings: dict[SurveyItem, Rating] = Field(min_length=1)
    comment: str = Field(default="", max_length=2000)


class Draft(BaseModel):
    question_id: str
    text: str = Field(max_length=MAX_ANSWER)


def _job_by_link(rt, link: str) -> Job:
    with rt.db() as db:
        job = db.exec(select(Job).where(Job.link_token == link)).first()
    if job is None:
        raise HTTPException(404, "This interview link is not valid.")
    return job


def _by_token(rt, token: str) -> InterviewRow:
    with rt.db() as db:
        row = db.exec(select(InterviewRow).where(InterviewRow.token == token)).first()
    if row is None:
        raise HTTPException(404, "This interview was not found.")
    return row


def _is_open(job: Job) -> bool:
    profile = job.profile or {}
    return job.status == "ready" and bool(profile.get("required_skills") or profile.get("preferred_skills"))


@router.get("/apply/{link}")
def job_welcome(link: str, rt: RuntimeDep) -> dict[str, Any]:
    job, cfg = _job_by_link(rt, link), rt.settings
    seniority = (job.profile or {}).get("seniority", "mid")
    return {"title": job.title, "open": _is_open(job), "max_questions": cfg.planner.budgets[seniority],
            "question_time_limit_s": cfg.adaptive.question_time_limit_s,
            "session_time_limit_s": cfg.adaptive.session_time_limit_s,
            "max_upload_mb": cfg.uploads.max_mb, "stores_raw_cv": cfg.privacy.store_raw_cv,
            "llm_is_external": cfg.llm.provider == "anthropic"}


@router.post("/apply/{link}", status_code=202)
def apply(link: str, rt: RuntimeDep, tasks: BackgroundTasks, cv: Annotated[UploadFile, File()],
          consent: Annotated[bool, Form()], consent_store_cv: Annotated[bool, Form()] = False) -> dict[str, str]:
    """Upload a CV. Returns the token used for every later request."""
    job = _job_by_link(rt, link)
    if not _is_open(job):
        raise HTTPException(409, "This interview is not open yet.")
    if not consent:
        raise HTTPException(422, "Your consent is needed to continue.")
    data = read_upload(cv, rt.settings.uploads.max_mb, {".pdf", ".docx"})
    row = InterviewRow(job_id=job.id, consent_at=now(), jd=job.profile)
    if rt.settings.privacy.store_raw_cv and consent_store_cv and (cipher := cv_cipher()):
        path = rt.raw_cv_path(row.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cipher.encrypt(data))
        row.raw_cv_stored = True
    with rt.db() as db:
        db.add(row)
        db.commit()
    # The original file name is dropped here: it often contains the person's name.
    tasks.add_task(workflow.ingest, rt, row.id, data, "cv" + cv.filename[cv.filename.rfind("."):].lower())
    return {"token": row.token}


def _question_view(row: InterviewRow, snapshot: SessionSnapshot, cfg: Settings) -> dict[str, Any] | None:
    question = snapshot.current
    if question is None:
        return None
    limit = cfg.adaptive.question_time_limit_s
    answered = sum(len(s.answers) for s in snapshot.states)
    view = {"id": question.id, "number": answered + 1,
            "total": answered + sum(s.remaining for s in snapshot.states), "text": question.text,
            "time_limit_s": limit, "remaining_s": max(0.0, limit - (time.time() - snapshot.shown_at)),
            "draft": row.draft}
    if cfg.candidate.show_skill:
        view["skill"] = next(s.plan.display for s in snapshot.states if s.plan.key == question.skill)
    return view


@router.get("/interview/{token}")
def interview_state(token: str, rt: RuntimeDep) -> dict[str, Any]:
    """Poll this. While interviewing, question=null means the next one is being prepared.

    The first response containing a question starts its timer; refreshing does not reset it.
    """
    row = _by_token(rt, token)
    if row.status == "interviewing" and row.snapshot["current"] and row.snapshot["shown_at"] is None:
        with rt.session_lock(row.id):
            row = workflow.load(rt, row.id)
            session = workflow.open_session(rt, row)
            session.mark_shown()
            workflow.save(rt, session)
            row = workflow.load(rt, row.id)
    with rt.db() as db:
        job = db.get(Job, row.job_id)
        surveyed = db.get(SurveyRow, row.id) is not None
    view: dict[str, Any] = {"status": row.status, "step": row.step, "error": row.error, "job_title": job.title,
                            "apply_link": job.link_token, "question": None}
    if row.status == "review":
        view.update(redacted_cv=row.cv_text, redactions=row.redactions)
    if row.settings:
        cfg = Settings.model_validate(row.settings)
        snapshot = SessionSnapshot.model_validate(row.snapshot)
        if row.status == "ready":
            view["max_questions"] = sum(s.remaining for s in snapshot.states)
        if row.status == "interviewing":
            view["question"] = _question_view(row, snapshot, cfg)
        if row.status == "completed":
            view["survey"] = "done" if surveyed else "open" if cfg.candidate.show_survey else "off"
        if row.status == "completed" and cfg.candidate.show_feedback:
            view["feedback"] = row.report["feedback"]
        if row.status == "completed" and cfg.candidate.show_scores:
            view["fit_score"] = row.fit_score
    return view


@router.post("/interview/{token}/confirm", status_code=202)
def confirm_redaction(token: str, body: Confirm, rt: RuntimeDep, tasks: BackgroundTasks) -> dict[str, str]:
    """The candidate accepts the redacted text, optionally hiding more words. Then the LLM is used."""
    row = _by_token(rt, token)
    with rt.session_lock(row.id):
        row = workflow.load(rt, row.id)
        if row.status != "review":
            raise HTTPException(409, "The CV has already been confirmed.")
        result = workflow.redact_more(row, body.hide)
        workflow.update(rt, row.id, status="processing", step="finding_skills", error=None, cv_text=result.text,
                        redactions=result.counts)
    tasks.add_task(workflow.prepare, rt, row.id)
    return {"status": "processing"}


@router.post("/interview/{token}/start", status_code=202)
def start(token: str, rt: RuntimeDep, tasks: BackgroundTasks) -> dict[str, str]:
    row = _by_token(rt, token)
    with rt.session_lock(row.id):
        if workflow.load(rt, row.id).status != "ready":
            raise HTTPException(409, "The interview cannot be started now.")
        workflow.update(rt, row.id, status="interviewing", step="interviewing", started_at=now())
    tasks.add_task(workflow.advance, rt, row.id)
    return {"status": "interviewing"}


@router.put("/interview/{token}/draft", status_code=204)
def save_draft(token: str, body: Draft, rt: RuntimeDep) -> None:
    row = _by_token(rt, token)
    with rt.session_lock(row.id):
        row = workflow.load(rt, row.id)
        current = (row.snapshot or {}).get("current")
        if row.status != "interviewing" or not current or current["id"] != body.question_id:
            raise HTTPException(409, "This question is no longer open.")
        workflow.update(rt, row.id, draft=body.text)


@router.post("/interview/{token}/answer", status_code=202)
def submit_answer(token: str, body: Draft, rt: RuntimeDep, tasks: BackgroundTasks) -> dict[str, Any]:
    """question_id guards against double submission. The next question is prepared in the background."""
    row = _by_token(rt, token)
    with rt.session_lock(row.id):
        row = workflow.load(rt, row.id)
        current = (row.snapshot or {}).get("current")
        if row.status != "interviewing" or not current or current["id"] != body.question_id:
            raise HTTPException(409, "This question was already answered.")
        session = workflow.open_session(rt, row)
        record = session.submit_answer(body.text)
        workflow.save(rt, session, draft="")
        show_score = session.services.settings.candidate.show_scores
    tasks.add_task(workflow.advance, rt, row.id)
    return {"accepted": True, **({"score": record.result.score} if show_score else {})}


@router.post("/interview/{token}/end", status_code=202)
def end_early(token: str, rt: RuntimeDep, tasks: BackgroundTasks) -> dict[str, str]:
    row = _by_token(rt, token)
    with rt.session_lock(row.id):
        row = workflow.load(rt, row.id)
        if row.status != "interviewing":
            raise HTTPException(409, "The interview is not running.")
        session = workflow.open_session(rt, row)
        session.end("ended_by_candidate")
        workflow.save(rt, session, status="reporting", step="reporting")
    tasks.add_task(workflow.advance, rt, row.id)
    return {"status": "reporting"}


@router.post("/interview/{token}/survey", status_code=201)
def submit_survey(token: str, body: Survey, rt: RuntimeDep) -> dict[str, bool]:
    """Stored for research only. It has no effect on the report."""
    row = _by_token(rt, token)
    if row.status != "completed" or not Settings.model_validate(row.settings).candidate.show_survey:
        raise HTTPException(409, "The survey is not open.")
    with rt.session_lock(row.id), rt.db() as db:
        if db.get(SurveyRow, row.id):
            raise HTTPException(409, "You have already answered the survey.")
        db.add(SurveyRow(interview_id=row.id, ratings=body.ratings, comment=body.comment.strip()))
        db.commit()
    return {"accepted": True}
