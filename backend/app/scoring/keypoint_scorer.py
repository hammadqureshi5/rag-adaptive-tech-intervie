"""SBERT key-point scoring: the only scoring method. Nothing here may import an LLM."""
from __future__ import annotations

import re

import numpy as np

from app.models.schemas import KeyPoint, KeyPointSimilarity, ScoreResult
from app.scoring.calibration import Calibrator

_FENCE = re.compile(r"```[^\n`]*\n?(.*?)(?:```|\Z)", re.S)
_ABBREVIATION = re.compile(r"\b(e\.g|i\.e|etc|vs|cf|approx)\.", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def split_units(answer: str) -> list[str]:
    """Sentences plus whole fenced code blocks, in order of appearance."""
    units: list[str] = []

    def add_prose(text: str) -> None:
        for line in text.splitlines():
            line = _ABBREVIATION.sub(lambda m: m.group(1) + "\0", _BULLET.sub("", line)).strip()
            units.extend(s.replace("\0", ".").strip() for s in _SENTENCE.split(line)
                         if re.search(r"\w", s))

    position = 0
    for match in _FENCE.finditer(answer):
        add_prose(answer[position:match.start()])
        if match.group(1).strip():
            units.append(match.group(1).strip())
        position = match.end()
    add_prose(answer[position:])
    return units


def weighted_score(similarities: list[float], weights: list[float]) -> float:
    """sum(w_i * sim_i) / sum(w_i)"""
    return float(np.dot(similarities, weights) / np.sum(weights))


class KeyPointScorer:
    def __init__(self, embedder, calibrator: Calibrator, covered_threshold: float):
        self._embedder = embedder
        self._calibrator = calibrator
        self._covered = covered_threshold

    @property
    def calibrated(self) -> bool:
        return self._calibrator.kind != "identity"

    def precompute(self, key_points: list[KeyPoint]) -> None:
        self._embedder.encode([k.text for k in key_points], cache=True)

    def score(self, answer: str, key_points: list[KeyPoint]) -> ScoreResult:
        """sim_i = max over answer units of cosine(unit, key point i), floored at 0."""
        if not key_points:
            raise ValueError("cannot score without key points")
        units = split_units(answer)
        best_units, sims = [""] * len(key_points), [0.0] * len(key_points)
        if units:
            matrix = self._embedder.encode(units) @ self._embedder.encode(
                [k.text for k in key_points], cache=True).T
            best = matrix.argmax(axis=0)
            best_units = [units[int(b)] for b in best]
            sims = [float(np.clip(matrix[b, i], 0.0, 1.0)) for i, b in enumerate(best)]
        raw = weighted_score(sims, [k.weight for k in key_points])
        return ScoreResult(
            raw=raw,
            # An empty answer scores 0 by definition, whatever the calibration intercept.
            score=self._calibrator.apply(raw) if units else 0.0,
            calibrated=self.calibrated,
            key_points=[KeyPointSimilarity(text=k.text, weight=k.weight, similarity=sims[i],
                                           covered=sims[i] >= self._covered, best_unit=best_units[i])
                        for i, k in enumerate(key_points)])
