"""Recruiter endpoints: jobs, their candidates, reports, logs and replay."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlmodel import delete, func, select

from app import workflow
from app.api.deps import RuntimeDep, require_admin
from app.api.uploads import read_upload
from app.core.db import GeneratedRow, InterviewRow, Job, SurveyRow
from app.core.logging import read_events
from app.ingest.cv_parser import CVParseError, parse_cv
from app.models.schemas import AnswerRecord, JDProfile, JDSkill, Report, Seniority
from app.replay import ReplayError, ReplayResult, replay
from app.report.export import answers_csv, report_pdf, skills_csv

router = APIRouter(prefix="/api", tags=["recruiter"], dependencies=[Depends(require_admin)])


class JobCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=20, max_length=30000)


class JobUpdate(BaseModel):
    seniority: Seniority | None = None
    required_skills: list[JDSkill] | None = None
    preferred_skills: list[JDSkill] | None = None


class JobView(BaseModel):
    id: str
    link_token: str
    title: str
    description: str
    status: str
    error: str | None
    profile: JDProfile | None
    created_at: Any
    candidates: int = 0


def _job(db, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return job


def _row(rt, session_id: str) -> InterviewRow:
    try:
        return workflow.load(rt, session_id)
    except LookupError:
        raise HTTPException(404, "Interview not found.") from None


@router.post("/jobs", response_model=JobView, status_code=202)
def create_job(body: JobCreate, rt: RuntimeDep, tasks: BackgroundTasks):
    """Skills are extracted in the background; poll the job until its status is 'ready'."""
    job = Job(title=body.title.strip(), description=body.description)
    with rt.db() as db:
        db.add(job)
        db.commit()
    tasks.add_task(workflow.process_job, rt, job.id)
    return job.model_dump()


@router.post("/jobs/parse-file")
def parse_job_file(file: UploadFile, rt: RuntimeDep) -> dict[str, str]:
    """Turn an uploaded job description (PDF, DOCX, TXT or MD) into editable text."""
    data = read_upload(file, rt.settings.uploads.max_mb, {".pdf", ".docx", ".txt", ".md"})
    try:
        name = file.filename.lower()
        text = data.decode("utf-8-sig") if name.endswith((".txt", ".md")) else parse_cv(data, name)
    except (CVParseError, UnicodeDecodeError):
        raise HTTPException(422, "This file could not be read.") from None
    return {"text": text}


@router.get("/jobs", response_model=list[JobView])
def list_jobs(rt: RuntimeDep):
    with rt.db() as db:
        counts = dict(db.exec(select(InterviewRow.job_id, func.count()).group_by(InterviewRow.job_id)).all())
        jobs = db.exec(select(Job).order_by(Job.created_at.desc())).all()
    return [{**j.model_dump(), "candidates": counts.get(j.id, 0)} for j in jobs]


@router.get("/jobs/{job_id}", response_model=JobView)
def get_job(job_id: str, rt: RuntimeDep):
    with rt.db() as db:
        job = _job(db, job_id)
        count = db.exec(select(func.count()).where(InterviewRow.job_id == job_id)).one()
    return {**job.model_dump(), "candidates": count}


@router.patch("/jobs/{job_id}", response_model=JobView)
def update_job(job_id: str, body: JobUpdate, rt: RuntimeDep):
    """Correct the extracted skills or seniority. Applies to candidates who apply afterwards."""
    with rt.db() as db:
        job = _job(db, job_id)
        if job.status == "processing":
            raise HTTPException(409, "Skills are still being extracted.")
        base = JDProfile.model_validate(job.profile or {"title": job.title, "seniority": "mid", "required_skills": []})
        changes = {k: v for k, v in body if v is not None}
        profile = JDProfile.model_validate(base.model_copy(update=changes).model_dump())
        if not profile.required_skills and not profile.preferred_skills:
            raise HTTPException(422, "Keep at least one skill.")
        job.profile, job.status, job.error = profile.model_dump(), "ready", None
        db.add(job)
        db.commit()
    return job.model_dump()


@router.post("/jobs/{job_id}/extract", response_model=JobView, status_code=202)
def retry_extraction(job_id: str, rt: RuntimeDep, tasks: BackgroundTasks):
    with rt.db() as db:
        job = _job(db, job_id)
        if job.status == "processing":
            raise HTTPException(409, "Skills are already being extracted.")
        job.status, job.error = "processing", None
        db.add(job)
        db.commit()
    tasks.add_task(workflow.process_job, rt, job_id)
    return job.model_dump()


def _summary(row: InterviewRow) -> dict[str, Any]:
    return {k: getattr(row, k) for k in ("id", "job_id", "status", "step", "error", "fit_score", "answered",
                                         "created_at", "started_at", "completed_at")}


@router.get("/jobs/{job_id}/interviews")
def list_interviews(job_id: str, rt: RuntimeDep) -> list[dict[str, Any]]:
    with rt.db() as db:
        _job(db, job_id)
        rows = db.exec(select(InterviewRow).where(InterviewRow.job_id == job_id)
                       .order_by(InterviewRow.created_at.desc())).all()
    return [_summary(r) for r in rows]


def _answers(row: InterviewRow) -> list[dict[str, Any]]:
    """All answers in the order they were given."""
    snapshot = row.snapshot or {}
    order = {q["id"]: n for n, q in enumerate(snapshot.get("asked", []))}
    return sorted((a for s in snapshot.get("states", []) for a in s["answers"]), key=lambda a: order[a["question"]["id"]])


@router.get("/interviews/{session_id}")
def get_interview(session_id: str, rt: RuntimeDep) -> dict[str, Any]:
    """Everything the dashboard needs: plan, per-skill answers with key-point scores, report."""
    row = _row(rt, session_id)
    snapshot = row.snapshot or {}
    transcript = [{"number": n, **a} for n, a in enumerate(_answers(row), start=1)]
    with rt.db() as db:
        title = db.get(Job, row.job_id).title
    return {**_summary(row), "job_title": title, "seniority": row.jd["seniority"], "redactions": row.redactions, "plan": snapshot.get("plan"),
            "active_s": snapshot.get("active_s"), "transcript": transcript, "report": row.report,
            "settings": row.settings, "knowledge": row.knowledge}


@router.delete("/interviews/{session_id}", status_code=204)
def delete_interview(session_id: str, rt: RuntimeDep) -> None:
    """Erase a candidate: database row, log, raw CV and any unreviewed questions made for them."""
    _row(rt, session_id)
    with rt.session_lock(session_id):
        with rt.db() as db:
            db.exec(delete(GeneratedRow).where(GeneratedRow.interview_id == session_id,
                                               GeneratedRow.status != "approved"))
            db.exec(delete(SurveyRow).where(SurveyRow.interview_id == session_id))
            db.exec(delete(InterviewRow).where(InterviewRow.id == session_id))
            db.commit()
        rt.log_path(session_id).unlink(missing_ok=True)
        rt.raw_cv_path(session_id).unlink(missing_ok=True)


@router.get("/interviews/{session_id}/log", response_class=PlainTextResponse)
def get_log(session_id: str, rt: RuntimeDep) -> str:
    """The structured JSON-lines log."""
    _row(rt, session_id)
    path = rt.log_path(session_id)
    return path.read_text("utf-8") if path.exists() else ""


@router.get("/interviews/{session_id}/export", response_class=Response)
def export_interview(session_id: str, rt: RuntimeDep, kind: Literal["pdf", "skills", "answers"]) -> Response:
    """kind=pdf is the full report; 'skills' and 'answers' are CSV tables."""
    row = _row(rt, session_id)
    if row.report is None:
        raise HTTPException(409, "The report is not ready yet.")
    report = Report.model_validate(row.report)
    answers = [AnswerRecord.model_validate(a) for a in _answers(row)]
    if kind == "pdf":
        content, media, name = report_pdf(report, answers, f"Candidate {row.id[:6].upper()}"), "application/pdf", f"{row.id}.pdf"
    else:
        content = skills_csv(report) if kind == "skills" else answers_csv(report, answers)
        media, name = "text/csv; charset=utf-8", f"{row.id}-{kind}.csv"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/interviews/{session_id}/replay", response_model=ReplayResult)
def replay_interview(session_id: str, rt: RuntimeDep):
    """Recompute the session from its log and compare every number. Changes nothing."""
    if _row(rt, session_id).status != "completed":
        raise HTTPException(409, "Only a completed interview can be replayed.")
    try:
        return replay(read_events(rt.log_path(session_id)), rt.services_for)
    except (ReplayError, FileNotFoundError) as exc:
        raise HTTPException(409, str(exc)) from exc
