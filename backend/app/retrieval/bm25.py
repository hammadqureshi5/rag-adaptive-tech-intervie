"""Sparse retrieval."""
from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

Ranking = list[tuple[str, float]]


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9+#]*", text.lower())


class BM25Index:
    def __init__(self, ids: list[str], texts: list[str]):
        self._ids = ids
        self._index = BM25Okapi([tokenize(t) or ["_"] for t in texts]) if ids else None

    def search(self, query: str, allowed: set[str], top: int) -> Ranking:
        """Best `top` allowed documents with a positive score. Ties break by ID."""
        if self._index is None or not allowed:
            return []
        scores = self._index.get_scores(tokenize(query))
        hits = [(i, float(s)) for i, s in zip(self._ids, scores) if i in allowed and s > 0]
        return sorted(hits, key=lambda h: (-h[1], h[0]))[:top]
