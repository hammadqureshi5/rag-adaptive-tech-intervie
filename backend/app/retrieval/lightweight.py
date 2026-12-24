"""Model-free stand-ins for SBERT and the cross-encoder.

For unit tests and `--no-models` demo runs only. Scores from these are lexical
overlap, not semantic similarity, and must never be reported.
"""
from __future__ import annotations

import hashlib
import math

import numpy as np

from app.retrieval.bm25 import tokenize

_STOP = set("a an and are as at be by for from has have how in is it its of on or that the this to "
            "was what when which with you your would".split())


def _words(text: str) -> list[str]:
    return [w for w in tokenize(text) if w not in _STOP]


class HashingEmbedder:
    dim = 512

    def encode(self, texts: list[str], cache: bool = False) -> np.ndarray:
        rows = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in zip(rows, texts):
            for word in _words(text):
                row[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
            norm = np.linalg.norm(row)
            if norm:
                row /= norm
        return rows

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def save_cache(self) -> None:
        pass


class OverlapReranker:
    def logits(self, query: str, texts: list[str]) -> list[float]:
        q = set(_words(query))
        return [8.0 * len(q & set(_words(t))) / math.sqrt(max(1, len(q)) * max(1, len(set(_words(t))))) - 4.0
                for t in texts]
