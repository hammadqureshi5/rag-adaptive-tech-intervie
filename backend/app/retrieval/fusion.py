"""Reciprocal Rank Fusion."""
from __future__ import annotations

from app.retrieval.bm25 import Ranking


def reciprocal_rank_fusion(rankings: list[Ranking], k: int = 60) -> Ranking:
    """RRF(d) = sum over rankings of 1 / (k + rank(d)), with ranks starting at 1."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, (doc_id, _) in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
