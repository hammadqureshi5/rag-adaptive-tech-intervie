"""SBERT embeddings (with a disk cache) and FAISS flat search."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Protocol

import numpy as np

from app.retrieval.bm25 import Ranking


class Embedder(Protocol):
    def encode(self, texts: list[str], cache: bool = False) -> np.ndarray:
        """L2-normalised float32 rows, so a dot product is the cosine."""

    def count_tokens(self, text: str) -> int: ...


class SbertEmbedder:
    def __init__(self, model_name: str, max_seq_length: int, cache_dir: Path | None = None):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self._model.max_seq_length = max_seq_length
        self._cache: dict[str, np.ndarray] = {}
        self._dirty = False
        self._lock = threading.RLock()  # fast tokenizers are not thread-safe
        tag = hashlib.sha256(f"{model_name}|{max_seq_length}".encode()).hexdigest()[:12]
        self._file = cache_dir / f"embeddings-{tag}.npz" if cache_dir else None
        if self._file and self._file.exists():
            with np.load(self._file) as stored:
                self._cache = dict(zip(stored["keys"].tolist(), stored["vectors"]))

    def _run(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            return self._model.encode(texts, normalize_embeddings=True, convert_to_numpy=True,
                                      show_progress_bar=False).astype(np.float32)

    def encode(self, texts: list[str], cache: bool = False) -> np.ndarray:
        if not cache:
            return self._run(texts)
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        with self._lock:
            missing = {k: t for k, t in zip(keys, texts) if k not in self._cache}
            if missing:
                self._cache.update(zip(missing, self._run(list(missing.values()))))
                self._dirty = True
            return np.stack([self._cache[k] for k in keys])

    def save_cache(self) -> None:
        with self._lock:
            if self._file and self._dirty:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                np.savez(self._file, keys=np.array(list(self._cache)),
                         vectors=np.stack(list(self._cache.values())))
                self._dirty = False

    def count_tokens(self, text: str) -> int:
        with self._lock:
            return len(self._model.tokenizer.tokenize(text))


class DenseIndex:
    def __init__(self, ids: list[str], texts: list[str], embedder: Embedder):
        import faiss

        self._faiss = faiss
        self._ids = ids
        self._row = {doc_id: i for i, doc_id in enumerate(ids)}
        self._embedder = embedder
        self._index = None
        if ids:
            vectors = embedder.encode(texts, cache=True)
            self._index = faiss.IndexFlatIP(vectors.shape[1])
            self._index.add(vectors)

    def search(self, query: str, allowed: set[str], top: int) -> Ranking:
        rows = np.array(sorted(self._row[i] for i in allowed if i in self._row), dtype=np.int64)
        if self._index is None or not len(rows):
            return []
        params = self._faiss.SearchParameters(sel=self._faiss.IDSelectorBatch(rows))
        scores, found = self._index.search(self._embedder.encode([query]), min(top, len(rows)),
                                           params=params)
        hits = [(self._ids[r], float(s)) for r, s in zip(found[0], scores[0]) if r >= 0]
        return sorted(hits, key=lambda h: (-h[1], h[0]))
