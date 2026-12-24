"""Wires the stages together: shared Services, and one InterviewSession per candidate."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from app.adaptive.engine import next_tier, update_proficiency
from app.adaptive.selector import select_next, state_priority
from app.adaptive.stop_rule import stop_reason
from app.core.logging import EventLog
from app.core.settings import Settings
from app.generation.question_gen import QuestionService
from app.ingest.anonymiser import AnonymisedText, NerFunction, anonymise, spacy_ner
from app.ingest.cv_extract import extract_cv
from app.ingest.cv_parser import parse_cv
from app.ingest.jd_extract import extract_jd
from app.llm.base import LLMClient
from app.models.schemas import AnswerRecord, InterviewPlan, InterviewQuestion, JDProfile, Report, SkillState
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
class Services:
    settings: Settings
    taxonomy: Taxonomy
    kb: KnowledgeBase
    retriever: Retriever
    scorer: KeyPointScorer
    llm: LLMClient
    ner: NerFunction | None

    @classmethod
    def build(cls, settings: Settings, use_models: bool = True, llm: LLMClient | None = None) -> "Services":
        """use_models=False swaps in lexical stand-ins (tests, quick demo)."""
        if use_models:
            from app.core.settings import ROOT
            from app.retrieval.dense import SbertEmbedder
            from app.retrieval.rerank import CrossEncoderReranker
            embedder = SbertEmbedder(settings.models.embedder, settings.models.embedder_max_seq_length,
                                     ROOT / "data" / ".cache")
            reranker, ner = CrossEncoderReranker(settings.models.cross_encoder), spacy_ner(settings.models.spacy)
        else:
            from app.retrieval.lightweight import HashingEmbedder, OverlapReranker
            embedder, reranker, ner = HashingEmbedder(), OverlapReranker(), None
        taxonomy = Taxonomy.load(settings.resolve(settings.paths.taxonomy), embedder,
                                 settings.skills.embedding_threshold)
        bank = import_question_bank(settings.resolve(settings.paths.question_bank), taxonomy)
        if bank.errors:
            raise ValueError("question bank has errors:\n" + "\n".join(bank.errors))
        passages = load_passages(settings.resolve(settings.paths.passages), taxonomy,
                                 settings.retrieval.chunk_tokens, settings.retrieval.chunk_overlap,
                                 embedder.count_tokens)
        kb = KnowledgeBase.build(bank.questions, passages, embedder)
        scorer = KeyPointScorer(embedder, Calibrator.load(settings.resolve(settings.scoring.calibration_file)),
                                settings.scoring.covered_threshold)
        scorer.precompute([k for q in bank.questions for k in q.key_points])
        embedder.save_cache()
        return cls(settings, taxonomy, kb, Retriever(kb, reranker, settings.retrieval), scorer,
                   llm or make_llm(settings, taxonomy), ner)

    def ingest_cv(self, data: bytes, filename: str, known_names: tuple[str, ...] = ()) -> AnonymisedText:
        """Parse and redact. The result can be shown to the candidate before any LLM call."""
        return anonymise(parse_cv(data, filename), self.ner, self.taxonomy.terms, known_names)


class InterviewSession:
    def __init__(self, services: Services, session_id: str, log: EventLog,
                 clock: Callable[[], float] = time.monotonic):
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
        self._started: float | None = None
        self._shown_at = 0.0

    # ---- set-up ----
    def prepare(self, cv: AnonymisedText, title: str, description: str) -> InterviewPlan:
        s, cfg = self.services, self.services.settings
        self.log.emit("session_config", settings=cfg, calibrated=s.scorer.calibrated)
        self.log.emit("cv_anonymised", redactions=cv.counts)
        profile = extract_cv(cv.text, s.llm, s.taxonomy, self.log)
        self.jd = extract_jd(title, description, s.llm, s.taxonomy, self.log)
        matched = match_skills(profile, self.jd, s.taxonomy, cfg.skills.weight_required,
                               cfg.skills.weight_preferred, self.log)
        self.plan = build_plan(matched, self.jd.seniority, cfg.planner)
        self.states = [SkillState(plan=p, p=p.p0, tier=p.start_tier, budget=p.budget) for p in self.plan.skills]
        self.log.emit("plan", plan=self.plan)
        return self.plan

    # ---- interview loop ----
    def _elapsed(self) -> float:
        return 0.0 if self._started is None else self.clock() - self._started

    def next_question(self) -> InterviewQuestion | None:
        """The current unanswered question, else a new one, else None once finished."""
        if self.current or self.ended:
            return self.current
        cfg = self.services.settings
        a = cfg.adaptive
        if self._started is None:
            self._started = self.clock()
        service = QuestionService(self.services.retriever, self.services.llm, cfg.generation)
        while True:
            reason = stop_reason(self.states, self._elapsed(), a.epsilon, a.min_answers_required_skill,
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
            self._shown_at = self.clock()
            self.log.emit("question_asked", number=len(self.asked), id=question.id, text=question.text,
                          skill=question.skill, tier=question.tier, source=question.source,
                          key_points=question.key_points)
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
        a = self.services.settings.adaptive
        question = self.current
        state = next(s for s in self.states if s.plan.key == question.skill)
        elapsed = self.clock() - self._shown_at
        result = self.services.scorer.score(answer, question.key_points)
        p_after = update_proficiency(state.p, result.score, a.alpha)
        tier_after = next_tier(p_after, state.tier, a.tau_high, a.tau_low)
        record = AnswerRecord(question=question, answer=answer, result=result, p_before=state.p,
                              p_after=p_after, tier_before=state.tier, tier_after=tier_after,
                              elapsed_s=elapsed, late=elapsed > a.question_time_limit_s)
        state.answers.append(record)
        state.p, state.tier = p_after, tier_after
        self.current = None
        self.log.emit("answer_scored", question_id=question.id, skill=question.skill, answer=answer,
                      result=result, p_before=record.p_before, p_after=p_after,
                      tier_before=record.tier_before, tier_after=tier_after, elapsed_s=elapsed,
                      late=record.late)
        return record

    def end(self, reason: str) -> None:
        if not self.ended:
            self.ended, self.current = reason, None
            self.log.emit("interview_ended", reason=reason, elapsed_s=self._elapsed())

    def report(self) -> Report:
        if not self.ended:
            raise RuntimeError("the interview has not ended")
        s = self.services
        report = build_report(self.id, self.jd.title, self.jd.seniority, self.states, self.ended,
                              s.scorer.calibrated, s.settings, s.retriever, s.llm, self.log)
        self.log.emit("report", report=report)
        return report
