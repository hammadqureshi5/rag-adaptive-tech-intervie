"""Pydantic schemas shared by every stage of the pipeline."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["beginner", "intermediate", "advanced"]
Seniority = Literal["intern", "junior", "mid", "senior", "lead"]
Bloom = Literal["remember", "understand", "apply", "analyze", "evaluate", "create"]
LEVEL_TO_TIER: dict[str, int] = {"beginner": 1, "intermediate": 2, "advanced": 3}


# ---- LLM output schemas -------------------------------------------------
class CVSkill(BaseModel):
    name: str
    evidence: str = Field(min_length=1)
    years: float | None = None
    claimed_level: Level | None = None


class CVProject(BaseModel):
    title: str
    technologies: list[str] = []
    summary: str = ""


class CVProfile(BaseModel):
    skills: list[CVSkill]
    projects: list[CVProject] = []
    total_experience_years: float | None = None
    education_level: str | None = None


class JDSkill(BaseModel):
    name: str
    context: str = ""


class JDProfile(BaseModel):
    title: str
    seniority: Seniority
    required_skills: list[JDSkill]
    preferred_skills: list[JDSkill] = []


class GeneratedKeyPoint(BaseModel):
    text: str = Field(min_length=1)
    weight: float = 1.0
    source_passage_ids: list[str] = []


class GeneratedQuestion(BaseModel):
    question: str = Field(min_length=1)
    reference_answer: str = Field(min_length=1)
    key_points: list[GeneratedKeyPoint] = Field(min_length=3, max_length=5)
    bloom_level: Bloom


class FeedbackItem(BaseModel):
    skill: str
    feedback: str
    source_passage_ids: list[str] = []


class FeedbackText(BaseModel):
    summary: str
    items: list[FeedbackItem]


# ---- Skills and plan ----------------------------------------------------
class NormalisedSkill(BaseModel):
    key: str
    display: str
    known: bool
    method: Literal["alias", "embedding", "unknown"]
    similarity: float | None = None


class MatchedSkill(BaseModel):
    key: str
    display: str
    known: bool
    status: Literal["matched", "missing", "cv_only"]
    requirement: Literal["required", "preferred", "none"]
    weight: float
    claimed_level: Level | None = None
    cv_evidence: str = ""
    jd_context: str = ""


class SkillPlan(MatchedSkill):
    budget: int
    start_tier: int
    p0: float


class InterviewPlan(BaseModel):
    seniority: Seniority
    total_budget: int
    skills: list[SkillPlan]


# ---- Questions, retrieval and scoring -----------------------------------
class KeyPoint(BaseModel):
    text: str
    weight: float = Field(default=1.0, gt=0)
    source_passage_ids: list[str] = []


class BankQuestion(BaseModel):
    id: str
    question: str
    skill: str
    domain: str
    tier: int = Field(ge=1, le=3)
    bloom_level: Bloom
    reference_answers: list[str] = Field(min_length=1)
    key_points: list[KeyPoint] = Field(min_length=1)
    source: str = "curated"  # curated | generated (expert-approved)


class Passage(BaseModel):
    id: str
    text: str
    skill: str
    source: str
    title: str = ""
    tier: int | None = None


class InterviewQuestion(BaseModel):
    id: str
    text: str
    skill: str
    tier: int
    bloom_level: Bloom
    source: Literal["bank", "generated", "bank_fallback"]
    reference_answers: list[str]
    key_points: list[KeyPoint]
    passages: list[Passage] = []
    provenance: dict = {}


class KeyPointSimilarity(BaseModel):
    text: str
    weight: float
    similarity: float
    covered: bool
    best_unit: str = ""


class ScoreResult(BaseModel):
    raw: float
    score: float
    calibrated: bool
    key_points: list[KeyPointSimilarity]


class AnswerRecord(BaseModel):
    question: InterviewQuestion
    answer: str
    result: ScoreResult
    p_before: float
    p_after: float
    tier_before: int
    tier_after: int
    elapsed_s: float
    late: bool


class SkillState(BaseModel):
    plan: SkillPlan
    p: float
    tier: int
    budget: int
    answers: list[AnswerRecord] = []
    exhausted: bool = False

    @property
    def remaining(self) -> int:
        return 0 if self.exhausted else max(0, self.budget - len(self.answers))


class SessionSnapshot(BaseModel):
    """Everything needed to continue an interview after a refresh or a server restart."""
    jd: JDProfile
    plan: InterviewPlan
    states: list[SkillState]
    current: InterviewQuestion | None
    asked: list[InterviewQuestion]
    ended: str | None
    active_s: float
    shown_at: float | None
    events: int


# ---- Report -------------------------------------------------------------
Verdict = Literal["confirmed", "overstated", "understated", "not_claimed",
                  "insufficient_evidence"]


class SkillReport(BaseModel):
    key: str
    display: str
    status: str
    requirement: str
    weight: float
    p0: float
    p_final: float
    evidence_estimate: float | None
    final_tier: int
    questions: int
    mean_score: float | None
    claimed_level: Level | None
    demonstrated_level: Level | None
    verdict: Verdict


class Report(BaseModel):
    session_id: str
    title: str
    seniority: Seniority
    required_level: float
    fit_score: float | None
    fit_estimate: Literal["evidence_only", "p_t"]
    fit_score_evidence_only: float | None
    fit_score_p_t: float | None
    jd_weight_coverage: float
    calibrated: bool
    stop_reason: str
    skills: list[SkillReport]
    feedback: FeedbackText
    feedback_source: Literal["llm", "template"]
