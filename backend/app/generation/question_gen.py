"""Retrieve-or-generate. The LLM never sees candidate answers or scores here."""
from __future__ import annotations

from app.core.settings import GenerationSettings
from app.llm.base import LLMCallError, LLMClient, LLMOutputError, render_prompt, wrap_data
from app.models.schemas import (BankQuestion, GeneratedQuestion, InterviewQuestion, KeyPoint, Passage,
                                SkillPlan)
from app.retrieval.retriever import Hit, Retriever

BLOOM_BY_TIER = {
    1: "beginner - remember and understand: define, describe or explain a basic idea",
    2: "intermediate - apply and analyze: use the idea in a realistic task or diagnose a problem",
    3: "advanced - evaluate and create: weigh trade-offs, justify a design or solve an open problem",
}


class QuestionService:
    def __init__(self, retriever: Retriever, llm: LLMClient, cfg: GenerationSettings):
        self._retriever = retriever
        self._llm = llm
        self._cfg = cfg

    def next_question(self, skill: SkillPlan, tier: int, asked: list[InterviewQuestion],
                      question_id: str, log=None) -> InterviewQuestion | None:
        """None means this skill has no usable material left; the caller reallocates its budget."""
        mode = self._cfg.mode
        exclude = {q.id for q in asked}
        if mode in ("hybrid", "bank_only"):
            hits = self._retriever.questions(skill, tier, exclude, log)
            best = hits[0].score if hits else None
            use_bank = mode == "hybrid" and best is not None and best >= self._cfg.theta
            if mode == "hybrid":
                self._decide(log, skill, tier, "bank" if use_bank else "generate", best)
            if use_bank:
                return self._from_bank(hits[0], "bank", tier)
            if mode == "bank_only":
                return self._best_bank(skill, tier, exclude, "bank", log)
        try:
            return self._generate(skill, tier, asked, question_id, log)
        except (LLMOutputError, LLMCallError, _NoPassages) as exc:
            fallback = self._best_bank(skill, tier, exclude, "bank_fallback", log)
            if log:
                log.emit("generation_fallback", skill=skill.key, tier=tier, mode=mode,
                         reason=f"{type(exc).__name__}: {exc}", used=fallback.id if fallback else None)
            return fallback

    def _decide(self, log, skill, tier, decision, best) -> None:
        if log:
            log.emit("retrieve_or_generate", skill=skill.key, tier=tier, decision=decision,
                     best_bank_score=best, theta=self._cfg.theta)

    def _best_bank(self, skill, tier, exclude, source, log) -> InterviewQuestion | None:
        """Best remaining bank question ignoring theta: the target tier first, then the nearest."""
        for candidate in sorted((1, 2, 3), key=lambda t: (abs(t - tier), t)):
            hits = self._retriever.questions(skill, candidate, exclude, log)
            if hits:
                return self._from_bank(hits[0], source, tier)
        return None

    @staticmethod
    def _from_bank(hit: Hit, source: str, requested_tier: int) -> InterviewQuestion:
        q: BankQuestion = hit.item
        return InterviewQuestion(id=q.id, text=q.question, skill=q.skill, tier=q.tier,
                                 bloom_level=q.bloom_level, source=source,
                                 reference_answers=q.reference_answers, key_points=q.key_points,
                                 provenance={"rerank_score": hit.score, "requested_tier": requested_tier})

    def _generate(self, skill, tier, asked, question_id, log) -> InterviewQuestion:
        use_passages = self._cfg.mode != "generate_no_retrieval"
        passages: list[Passage] = []
        if use_passages:
            passages = [h.item for h in self._retriever.passages(skill, log)]
            if not passages:
                raise _NoPassages("no relevant passages")
        previous = "\n".join(f"- {q.text}" for q in asked if q.skill == skill.key) or "none"
        values = dict(skill=skill.display, tier=tier, bloom=BLOOM_BY_TIER[tier],
                      cv_evidence=wrap_data("cv_evidence", skill.cv_evidence or "none"),
                      jd_context=wrap_data("jd_context", skill.jd_context or "none"),
                      asked=wrap_data("asked_questions", previous))
        if use_passages:
            values["passages"] = "\n".join(wrap_data("passage", p.text, id=p.id, title=p.title) for p in passages)
        prompt = render_prompt("question_rag" if use_passages else "question_no_retrieval", **values)
        result = self._llm.generate_json(prompt, GeneratedQuestion, log)
        data = result.data
        valid = {p.id for p in passages}
        unknown = sorted({i for k in data.key_points for i in k.source_passage_ids} - valid)
        weighted = self._cfg.use_llm_key_point_weights and all(k.weight > 0 for k in data.key_points)
        question = InterviewQuestion(
            id=question_id, text=data.question, skill=skill.key, tier=tier, bloom_level=data.bloom_level,
            source="generated", reference_answers=[data.reference_answer],
            key_points=[KeyPoint(text=k.text, weight=k.weight if weighted else 1.0,
                                 source_passage_ids=[i for i in k.source_passage_ids if i in valid])
                        for k in data.key_points],
            passages=passages,
            provenance={"mode": self._cfg.mode, "prompt_hash": result.prompt_hash, "model": result.raw.model,
                        "repaired": result.repaired, "passage_ids": sorted(valid),
                        "unknown_citations": unknown, "llm_weights": [k.weight for k in data.key_points]})
        if log:
            log.emit("question_generated", question=question)
        return question


class _NoPassages(RuntimeError):
    pass
