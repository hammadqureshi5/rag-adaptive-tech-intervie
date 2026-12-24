"""Wires the stages together: shared Services, and one InterviewSession per candidate."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from app.adaptive.engine import next_tier, update_proficiency
from app.adaptive.selector import select_next, state_priority
from app.adaptive.stop_rule import stop_reason
from app.core.logging import EventLog
from app.core.knowledge import KnowledgeFiles, library_versions
from app.core.settings import ROOT, Settings
from app.generation.question_gen import QuestionService
from app.ingest.anonymiser import AnonymisedText, NerFunction, anonymise, spacy_ner
from app.ingest.cv_extract import extract_cv
from app.ingest.cv_parser import parse_cv
from app.ingest.jd_extract import extract_jd
from app.llm.base import LLMClient
from app.models.schemas import (AnswerRecord, InterviewPlan, InterviewQuestion, JDProfile, Report, SessionSnapshot,
                                SkillState)
from app.report.report_builder import build_report
from app.retrieval.index import KnowledgeBase, import_question_bank, load_passages
from app.retrieval.retriever import Retriever
from app.scoring.calibration import Calibrator
from app.scoring.keypoint_scorer import KeyPointScorer
from app.skills.matching import match_skills
from app.skills.planner import build_plan
from app.skills.taxonomy import Taxonomy


def make_llm(settings: Settings, taxonomy: Taxonomy) -> LLMClient:
    if settings.llm.provider == "ollama":
        from app.llm.ollama import OllamaLLM
        return OllamaLLM(settings.llm, settings.seed)
    if settings.llm.provider == "anthropic":
        from app.llm.anthropic import AnthropicLLM
        return AnthropicLLM(settings.llm)
    from app.llm.mock import MockLLM
    return MockLLM(taxonomy)


@dataclass
class Models:
    """The slow-to-load parts, shared by every Services instance."""
    embedder: object
    reranker: object
    ner: NerFunction | None

    @classmethod
    def load(cls, settings: Settings, use_models: bool = True) -> "Models":
        if not use_models:
            from app.retrieval.lightweight import HashingEmbedder, OverlapReranker
            return cls(HashingEmbedder(), OverlapReranker(), None)
        from app.retrieval.dense import SbertEmbedder
        from app.retrieval.rerank import CrossEncoderReranker
        return cls(SbertEmbedder(settings.models.embedder, settings.models.embedder_max_seq_length,
                                 ROOT / "data" / ".cache"),
                   CrossEncoderReranker(settings.models.cross_encoder), spacy_ner(settings.models.spacy))


@dataclass
class Services:
    settings: Settings
    taxonomy: Taxonomy
    kb: KnowledgeBase
    retriever: Retriever
    scorer: KeyPointScorer
    llm: LLMClient
    models: Models
    files: KnowledgeFiles
    calibrator: Calibrator

    @property
    def ner(self) -> NerFunction | None:
        return self.models.ner

    @classmethod
    def build(cls, settings: Settings, use_models: bool = True, llm: LLMClient | None = None,
              models: Models | None = None, files: KnowledgeFiles | None = None) -> "Services":
        """use_models=False swaps in lexical stand-ins (tests, quick demo)."""
        models = models or Models.load(settings, use_models)
        files = files or KnowledgeFiles.current(settings)
        embedder = models.embedder
        taxonomy = Taxonomy.load(files.taxonomy, embedder, settings.skills.embedding_threshold)
        bank = import_question_bank(files.bank, taxonomy)
        if bank.errors:
            raise ValueError("question bank has errors:\n" + "\n".join(bank.errors))
        passages = load_passages(files.passages, taxonomy, settings.retrieval.chunk_tokens,
                                 settings.retrieval.chunk_overlap, embedder.count_tokens)
        kb = KnowledgeBase.build(bank.questions, passages, embedder)
        calibrator = Calibrator.load(files.calibration)
        scorer = KeyPointScorer(embedder, calibrator, settings.scoring.covered_threshold)
        scorer.precompute([k for q in bank.questions for k in q.key_points])
        embedder.save_cache()
        return cls(settings, taxonomy, kb, Retriever(kb, models.reranker, settings.retrieval), scorer,
                   llm or make_llm(settings, taxonomy), models, files, calibrator)

    def with_settings(self, settings: Settings, llm: LLMClient | None = None) -> "Services":
        """Same indexes and models under different settings. (Chunking changes need a rebuild.)"""
        return Services(settings, self.taxonomy, self.kb,
                        Retriever(self.kb, self.models.reranker, settings.retrieval),
                        KeyPointScorer(self.models.embedder, self.calibrator, settings.scoring.covered_threshold),
                        llm or make_llm(settings, self.taxonomy), self.models, self.files, self.calibrator)

    def ingest_cv(self, data: bytes, filename: str, known_names: tuple[str, ...] = ()) -> AnonymisedText:
        """Parse and redact. The result can be shown to the candidate before any LLM call."""
        return anonymise(parse_cv(data, filename), self.ner, self.taxonomy.terms, known_names)


class InterviewSession:
    def __init__(self, services: Services, session_id: str, log: EventLog,
                 clock: Callable[[], float] = time.time):
        self.services = services
        self.id = session_id
        self.log = log
        self.clock = clock
        self.jd: JDProfile | None = None
        self.plan: InterviewPlan | None = None
        self.states: list[SkillState] = []
        self.current: InterviewQuestion | None = None
        self.asked: list[InterviewQuestion] = []
        self.ended: str | None = None
        # Time spent with a question on screen. Waiting for the system does not count.
        self.active_s = 0.0
        self.shown_at: float | None = None

    # ---- persistence ----
    def snapshot(self) -> SessionSnapshot:
        return SessionSnapshot(jd=self.jd, plan=self.plan, states=self.states, current=self.current,
                               asked=self.asked, ended=self.ended, active_s=self.active_s,
                               shown_at=self.shown_at, events=len(self.log.events))

    @classmethod
    def resume(cls, services: Services, session_id: str, snapshot: SessionSnapshot, log: EventLog,
               clock: Callable[[], float] = time.time) -> "InterviewSession":
        session = cls(services, session_id, log, clock)
        for name in ("jd", "plan", "states", "current", "asked", "ended", "active_s", "shown_at"):
            setattr(session, name, getattr(snapshot, name))
        return session

    # ---- set-up ----
    def prepare(self, cv: AnonymisedText, title: str, description: str, jd: JDProfile | None = None,
                on_step: Callable[[str], None] = lambda step: None) -> InterviewPlan:
        """Pass `jd` to use a profile already extracted (and perhaps corrected) for the job."""
        s, cfg = self.services, self.services.settings
        self.log.emit("session_config", settings=cfg, calibrated=s.scorer.calibrated,
                      knowledge=s.files.digest(), versions=library_versions())
        self.log.emit("session_input", cv_anonymised=cv.text, redactions=cv.counts, title=title,
                      description=description, jd=jd)
        on_step("finding_skills")
        profile = extract_cv(cv.text, s.llm, s.taxonomy, self.log)
        self.jd = jd or extract_jd(title, description, s.llm, s.taxonomy, self.log)
        on_step("planning")
        matched = match_skills(profile, self.jd, s.taxonomy, cfg.skills.weight_required,
                               cfg.skills.weight_preferred, self.log)
        self.plan = build_plan(matched, self.jd.seniority, cfg.planner)
        self.states = [SkillState(plan=p, p=p.p0, tier=p.start_tier, budget=p.budget) for p in self.plan.skills]
        self.log.emit("plan", plan=self.plan)
        return self.plan

    # ---- interview loop ----
    def mark_shown(self) -> None:
        """Start the question timer, once. Refreshing the page does not restart it."""
        if self.current and self.shown_at is None:
            self.shown_at = self.clock()
            self.log.emit("question_shown", id=self.current.id, at=self.shown_at)

    def next_question(self, show: bool = True) -> InterviewQuestion | None:
        """The current unanswered question, else a new one, else None once finished.

        show=False prepares it without starting the timer; call `mark_shown` on delivery.
        """
        if self.current or self.ended:
            return self.current
        cfg = self.services.settings
        a = cfg.adaptive
        service = QuestionService(self.services.retriever, self.services.llm, cfg.generation)
        while True:
            reason = stop_reason(self.states, self.active_s, a.epsilon, a.min_answers_required_skill,
                                 a.session_time_limit_s)
            if reason:
                self.end(reason)
                return None
            state = select_next(self.states, a.tau_high, a.unconfirmed_claim_bonus)
            self.log.emit("skill_selected", skill=state.plan.key, tier=state.tier, priorities={
                s.plan.key: state_priority(s, a.tau_high, a.unconfirmed_claim_bonus)
                for s in self.states if s.remaining > 0})
            question = service.next_question(state.plan, state.tier, self.asked,
                                             f"{self.id}-g{len(self.asked) + 1}", self.log)
            if question is None:
                self._reallocate(state)
                continue
            self.current = question
            self.asked.append(question)
            self.shown_at = None
            self.log.emit("question_asked", number=len(self.asked), id=question.id, text=question.text,
                          skill=question.skill, tier=question.tier, source=question.source,
                          key_points=question.key_points)
            if show:
                self.mark_shown()
            return question

    def _reallocate(self, state: SkillState) -> None:
        """No material left for this skill: move its budget to the best other JD skill."""
        freed = state.remaining
        state.exhausted = True
        cfg = self.services.settings
        others = [s for s in self.states if not s.exhausted and s.plan.weight > 0 and s.budget > 0]
        target = max(others, default=None, key=lambda s: state_priority(
            s, cfg.adaptive.tau_high, cfg.adaptive.unconfirmed_claim_bonus))
        if target:
            target.budget += freed
        self.log.emit("skill_exhausted", skill=state.plan.key, freed=freed,
                      moved_to=target.plan.key if target else None)

    def submit_answer(self, answer: str) -> AnswerRecord:
        if self.current is None:
            raise RuntimeError("there is no question to answer")
        self.mark_shown()  # no-op unless the client never fetched the question
        a = self.services.settings.adaptive
        question = self.current
        state = next(s for s in self.states if s.plan.key == question.skill)
        submitted_at = self.clock()
        elapsed = max(0.0, submitted_at - self.shown_at)
        self.active_s += elapsed
        result = self.services.scorer.score(answer, question.key_points)
        p_after = update_proficiency(state.p, result.score, a.alpha)
        tier_after = next_tier(p_after, state.tier, a.tau_high, a.tau_low)
        record = AnswerRecord(question=question, answer=answer, result=result, p_before=state.p,
                              p_after=p_after, tier_before=state.tier, tier_after=tier_after,
                              elapsed_s=elapsed, late=elapsed > a.question_time_limit_s)
        state.answers.append(record)
        state.p, state.tier = p_after, tier_after
        self.current, self.shown_at = None, None
        self.log.emit("answer_scored", question_id=question.id, skill=question.skill, answer=answer,
                      result=result, p_before=record.p_before, p_after=p_after,
                      tier_before=record.tier_before, tier_after=tier_after, elapsed_s=elapsed,
                      late=record.late, submitted_at=submitted_at)
        return record

    def end(self, reason: str) -> None:
        if not self.ended:
            self.ended, self.current = reason, None
            self.log.emit("interview_ended", reason=reason, active_s=self.active_s)

    def report(self) -> Report:
        if not self.ended:
            raise RuntimeError("the interview has not ended")
        s = self.services
        report = build_report(self.id, self.jd.title, self.jd.seniority, self.states, self.ended,
                              s.scorer.calibrated, s.settings, s.retriever, s.llm, self.log)
        self.log.emit("report", report=report)
        return report
