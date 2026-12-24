"""Skill normalisation: alias lookup, then embedding similarity, else 'unknown'."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import yaml

from app.models.schemas import NormalisedSkill

# Aliases that are also ordinary English words: free-text scanning only accepts
# them when they are not written entirely in lower case.
AMBIGUOUS = {"rest", "go", "r", "c", "spring", "express", "excel", "spark", "swift",
             "rust", "ruby", "flask", "helm", "react", "agile"}
_NOISE = re.compile(r"\b(programming|language|framework|library|development|basics)\b")
_VERSION = re.compile(r"\s+v?\d+(\.\d+)*(\+|\.x)?$")


def clean(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower()).strip(" .,;:")


class Taxonomy:
    def __init__(self, entries: dict[str, dict], embedder=None, threshold: float = 0.80):
        self.entries = entries
        self.threshold = threshold
        self._embedder = embedder
        self._canonical_vectors: np.ndarray | None = None
        self._keys = list(entries)
        self._alias: dict[str, str] = {}
        for key, entry in entries.items():
            for alias in [key, key.replace("_", " "), entry["display"], *entry["aliases"]]:
                alias = clean(str(alias))
                if self._alias.setdefault(alias, key) != key:
                    raise ValueError(f"alias {alias!r} maps to both {self._alias[alias]!r} and {key!r}")

    @classmethod
    def load(cls, path: Path, embedder=None, threshold: float = 0.80) -> "Taxonomy":
        raw = yaml.safe_load(path.read_text("utf-8"))
        entries = {str(key): {"display": entry.get("display", str(key).replace("_", " ").title()),
                              "aliases": entry.get("aliases", []), "domain": entry["domain"]}
                   for key, entry in raw.items()}
        return cls(entries, embedder, threshold)

    def display(self, key: str) -> str:
        return self.entries[key]["display"] if key in self.entries else key

    @property
    def terms(self) -> set[str]:
        """Every known skill string, lower case. The anonymiser never redacts these."""
        return set(self._alias)

    def normalise(self, name: str) -> NormalisedSkill:
        base = clean(name)
        unversioned = _VERSION.sub("", base)
        for variant in (base, unversioned, clean(_NOISE.sub("", unversioned))):
            if variant in self._alias:
                key = self._alias[variant]
                return NormalisedSkill(key=key, display=self.display(key), known=True, method="alias")
        similarity = None
        if self._embedder is not None and base:
            if self._canonical_vectors is None:
                self._canonical_vectors = self._embedder.encode([self.display(k) for k in self._keys])
            scores = self._canonical_vectors @ self._embedder.encode([name])[0]
            best = int(np.argmax(scores))
            similarity = float(scores[best])
            if similarity >= self.threshold:
                key = self._keys[best]
                return NormalisedSkill(key=key, display=self.display(key), known=True,
                                       method="embedding", similarity=similarity)
        return NormalisedSkill(key=base, display=name.strip(), known=False, method="unknown",
                               similarity=similarity)

    def scan(self, text: str) -> list[tuple[str, str]]:
        """Find known skills in free text; returns (key, first line mentioning it)."""
        found: dict[str, tuple[int, str]] = {}
        position = 0
        for line in text.splitlines():
            for alias, key in self._alias.items():
                if key in found:
                    continue
                pattern = rf"(?<![\w+#.]){re.escape(alias)}(?![\w+#])"
                for match in re.finditer(pattern, line, re.IGNORECASE):
                    if alias in AMBIGUOUS and match.group().islower():
                        continue
                    found[key] = (position + match.start(), line.strip())
                    break
            position += len(line) + 1
        return [(key, line) for key, (_, line) in sorted(found.items(), key=lambda i: i[1][0])]
