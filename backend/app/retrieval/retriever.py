"""BM25 + dense -> RRF -> cross-encoder, with every stage logged."""
from __future__ import annotations

from dataclasses import dataclass

from app.core.settings import RetrievalSettings
from app.models.schemas import BankQuestion, MatchedSkill, Passage
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.index import Collection, KnowledgeBase
from app.retrieval.rerank import Reranker, normalise_logit


@dataclass
class Hit:
    item: BankQuestion | Passage
    score: float  # normalised re-ranker score in (0, 1)


def bank_query(skill: MatchedSkill) -> str:
    """JD requirement context + skill name, WITHOUT CV evidence.

    With CV evidence in the query, the re-ranker score (and so whether a candidate got a
    bank or a generated question) depended on how much their CV said about the skill.
    Now every candidate for a job gets the same scores for the same skill and tier.
    """
    return " ".join(p.strip() for p in (skill.jd_context, skill.display) if p.strip())


def passage_query(skill: MatchedSkill) -> str:
    """JD requirement context + CV evidence for the skill + skill name."""
    return " ".join(p.strip() for p in (skill.jd_context, skill.cv_evidence, skill.display) if p.strip())


class Retriever:
    def __init__(self, kb: KnowledgeBase, reranker: Reranker, cfg: RetrievalSettings):
        self._kb = kb
        self._reranker = reranker
        self._cfg = cfg

    def _search(self, kind: str, collection: Collection, text_of, query: str, allowed: set[str],
                keep: int, log, **context) -> list[Hit]:
        cfg = self._cfg
        sparse = collection.bm25.search(query, allowed, cfg.candidates_per_retriever)
        dense = collection.dense.search(query, allowed, cfg.candidates_per_retriever)
        fused = reciprocal_rank_fusion([sparse, dense], cfg.rrf_k)
        top = [doc_id for doc_id, _ in fused[:cfg.rerank_top]]
        logits = self._reranker.logits(query, [text_of(collection.items[i]) for i in top]) if top else []
        ranked = sorted(zip(top, logits), key=lambda r: (-r[1], r[0]))
        hits = [Hit(collection.items[i], normalise_logit(s)) for i, s in ranked[:keep]]
        if log:
            log.emit("retrieval", kind=kind, query=query, **context, n_allowed=len(allowed),
                     bm25=sparse, dense=dense, rrf=fused,
                     rerank=[[i, s, normalise_logit(s)] for i, s in ranked],
                     final=[[h.item.id, h.score] for h in hits])
        return hits

    def questions(self, skill: MatchedSkill, tier: int, exclude: set[str], log=None) -> list[Hit]:
        """Unasked bank questions for exactly this skill and tier."""
        bank = self._kb.questions
        allowed = bank.ids_where(lambda q: q.skill == skill.key and q.tier == tier) - exclude
        return self._search("question", bank, lambda q: q.question, bank_query(skill), allowed,
                            self._cfg.keep_questions, log, skill=skill.key, tier=tier)

    def passages(self, skill: MatchedSkill, log=None) -> list[Hit]:
        """Passages tagged with the skill. If none are, search all and drop weak matches."""
        corpus = self._kb.passages
        allowed = corpus.ids_where(lambda p: p.skill == skill.key)
        relaxed = not allowed
        hits = self._search("passage", corpus, lambda p: f"{p.title}. {p.text}", passage_query(skill),
                            set(corpus.items) if relaxed else allowed, self._cfg.keep_passages, log,
                            skill=skill.key, skill_filter_relaxed=relaxed)
        return [h for h in hits if h.score >= self._cfg.relaxed_min_score] if relaxed else hits
