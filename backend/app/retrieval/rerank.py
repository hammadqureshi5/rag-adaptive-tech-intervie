"""Cross-encoder re-ranking."""
from __future__ import annotations

import math
import threading
from typing import Protocol


class Reranker(Protocol):
    def logits(self, query: str, texts: list[str]) -> list[float]: ...


def normalise_logit(logit: float) -> float:
    """Sigmoid: maps a cross-encoder logit to (0, 1). theta is applied on this scale."""
    if logit >= 0:
        return 1.0 / (1.0 + math.exp(-logit))
    return math.exp(logit) / (1.0 + math.exp(logit))


class CrossEncoderReranker:
    def __init__(self, model_name: str):
        import torch
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model_name, device="cpu")
        self._lock = threading.Lock()
        self._identity = torch.nn.Identity()  # raw logits; we normalise explicitly

    def logits(self, query: str, texts: list[str]) -> list[float]:
        with self._lock:
            scores = self._model.predict([(query, t) for t in texts], activation_fn=self._identity,
                                         show_progress_bar=False)
        return [float(s) for s in scores]
