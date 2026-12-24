"""Typed view of config/settings.yaml. No other module holds a tunable value."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[3]
ENV_PREFIX = "CVI_"

GenerationMode = Literal["hybrid", "bank_only", "generate_only", "generate_no_retrieval"]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())


class ModelSettings(_Section):
    embedder: str
    embedder_max_seq_length: int = Field(gt=0, le=512)
    cross_encoder: str
    spacy: str


class LLMSettings(_Section):
    provider: Literal["mock", "ollama", "anthropic"]
    ollama_model: str
    ollama_url: str
    ollama_num_ctx: int
    anthropic_model: str
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"]
    max_tokens: int
    timeout_s: float


class SkillSettings(_Section):
    embedding_threshold: float = Field(ge=0, le=1)
    weight_required: float = Field(gt=0)
    weight_preferred: float = Field(gt=0)


class PlannerSettings(_Section):
    budgets: dict[str, int]
    max_questions_per_skill: int = Field(ge=1)
    default_start_tier: dict[str, int]
    max_start_tier: dict[str, int]
    p0_by_tier: dict[int, float]


class RetrievalSettings(_Section):
    chunk_tokens: int = Field(gt=0)
    chunk_overlap: int = Field(ge=0)
    candidates_per_retriever: int = Field(gt=0)
    rrf_k: int = Field(ge=0)
    rerank_top: int = Field(gt=0)
    keep_passages: int = Field(gt=0)
    keep_questions: int = Field(gt=0)
    relaxed_min_score: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _overlap(self):
        if self.chunk_overlap >= self.chunk_tokens:
            raise ValueError("chunk_overlap must be smaller than chunk_tokens")
        return self


class GenerationSettings(_Section):
    mode: GenerationMode
    theta: float = Field(ge=0, le=1)
    use_llm_key_point_weights: bool


class ScoringSettings(_Section):
    covered_threshold: float = Field(ge=0, le=1)
    calibration_file: str


class AdaptiveSettings(_Section):
    alpha: float = Field(gt=0, lt=1)
    tau_high: float = Field(ge=0, le=1)
    tau_low: float = Field(ge=0, le=1)
    epsilon: float = Field(gt=0)
    min_answers_required_skill: int = Field(ge=1)
    unconfirmed_claim_bonus: float = Field(ge=0)
    question_time_limit_s: float = Field(gt=0)
    session_time_limit_s: float = Field(gt=0)

    @model_validator(mode="after")
    def _order(self):
        if self.tau_low >= self.tau_high:
            raise ValueError("tau_low must be below tau_high")
        return self


class ReportSettings(_Section):
    headline_estimate: Literal["evidence_only", "p_t"]
    min_answers_for_verdict: int = Field(ge=1)
    weak_skill_threshold: float = Field(ge=0, le=1)
    required_level: dict[str, float]


class PrivacySettings(_Section):
    store_raw_cv: bool


class CandidateSettings(_Section):
    show_scores: bool
    show_skill: bool
    show_feedback: bool
    show_survey: bool = True  # default keeps settings stored before M3 readable


class UploadSettings(_Section):
    max_mb: float = Field(gt=0)
    max_characters: int = Field(gt=0)


class PathSettings(_Section):
    taxonomy: str
    question_bank: str
    passages: str
    logs: str
    database: str
    raw_cvs: str
    evaluation_data: str = "data"
    evaluation_results: str = "backend/eval/results"


class Settings(_Section):
    seed: int
    models: ModelSettings
    llm: LLMSettings
    skills: SkillSettings
    planner: PlannerSettings
    retrieval: RetrievalSettings
    generation: GenerationSettings
    scoring: ScoringSettings
    adaptive: AdaptiveSettings
    report: ReportSettings
    privacy: PrivacySettings
    candidate: CandidateSettings
    uploads: UploadSettings
    paths: PathSettings

    def resolve(self, relative: str) -> Path:
        path = Path(relative)
        return path if path.is_absolute() else ROOT / path


def _apply_env(raw: dict[str, Any], env: dict[str, str]) -> None:
    for name, value in env.items():
        if not name.startswith(ENV_PREFIX):
            continue
        *parents, leaf = name[len(ENV_PREFIX):].lower().split("__")
        node = raw
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = yaml.safe_load(value)


def settings_file() -> Path:
    """INTERVIEW_SETTINGS selects another settings file (a second study, or tests)."""
    return Path(os.environ.get("INTERVIEW_SETTINGS") or ROOT / "config" / "settings.yaml")


def load_settings(path: Path | None = None, env: dict[str, str] | None = None) -> Settings:
    raw = yaml.safe_load((path or settings_file()).read_text("utf-8"))
    _apply_env(raw, dict(os.environ) if env is None else env)
    return Settings.model_validate(raw)
