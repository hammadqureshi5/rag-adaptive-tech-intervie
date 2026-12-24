"""SQLite tables. Large structured values are JSON columns validated by Pydantic on use."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import JSON, Column, event
from sqlmodel import Field, SQLModel, create_engine


def new_id() -> str:
    return secrets.token_hex(6)


def new_token() -> str:
    """Unguessable: this is the only credential a candidate has."""
    return secrets.token_urlsafe(24)


def now() -> datetime:
    return datetime.now(timezone.utc)


class Job(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    link_token: str = Field(default_factory=new_token, unique=True, index=True)
    title: str
    description: str
    status: str = "processing"  # processing | ready | failed
    error: str | None = None
    profile: dict | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now)


class InterviewRow(SQLModel, table=True):
    """status: processing | review | ready | interviewing | reporting | completed | failed"""
    __tablename__ = "interview"
    id: str = Field(default_factory=new_id, primary_key=True)
    token: str = Field(default_factory=new_token, unique=True, index=True)
    job_id: str = Field(foreign_key="job.id", index=True)
    status: str = "processing"
    step: str = "reading"
    error: str | None = None
    consent_at: datetime
    raw_cv_stored: bool = False
    cv_text: str | None = None  # anonymised
    redactions: dict | None = Field(default=None, sa_column=Column(JSON))
    jd: dict = Field(sa_column=Column(JSON))  # the job profile as it was when the candidate applied
    settings: dict | None = Field(default=None, sa_column=Column(JSON))
    knowledge: str | None = None
    snapshot: dict | None = Field(default=None, sa_column=Column(JSON))
    draft: str = ""
    report: dict | None = Field(default=None, sa_column=Column(JSON))
    fit_score: float | None = None
    answered: int = 0
    created_at: datetime = Field(default_factory=now)
    started_at: datetime | None = None
    completed_at: datetime | None = None


class GeneratedRow(SQLModel, table=True):
    """Every LLM-generated question, waiting for expert review."""
    __tablename__ = "generated_question"
    id: str = Field(primary_key=True)
    interview_id: str = Field(index=True)
    skill: str
    tier: int
    status: str = "pending"  # pending | approved | rejected
    payload: dict = Field(sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now)


class SurveyRow(SQLModel, table=True):
    """Candidate experience survey. Kept apart from the interview so recruiters do not see it."""
    __tablename__ = "survey"
    interview_id: str = Field(primary_key=True)
    ratings: dict = Field(sa_column=Column(JSON))
    comment: str = ""
    created_at: datetime = Field(default_factory=now)


class RatingRow(SQLModel, table=True):
    """One expert's rating of one blinded question. The generation mode is not stored here."""
    __tablename__ = "rating"
    set_id: str = Field(primary_key=True)
    item_id: str = Field(primary_key=True)
    rater: str = Field(primary_key=True)
    correctness: int
    relevance: int
    clarity: int
    difficulty: int
    factual_error: bool
    comment: str = ""


def make_engine(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _configure(connection, _):
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")

    SQLModel.metadata.create_all(engine)
    return engine
