"""The files that determine questions and scores, with content hashes and snapshots.

Each session is pinned to the snapshot it started with, so editing the bank, passages,
taxonomy or calibration never changes a running interview or an old session's replay.
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from app.core.settings import Settings


@dataclass(frozen=True)
class KnowledgeFiles:
    bank: Path
    passages: Path
    taxonomy: Path
    calibration: Path

    @classmethod
    def current(cls, settings: Settings) -> "KnowledgeFiles":
        r = settings.resolve
        return cls(r(settings.paths.question_bank), r(settings.paths.passages), r(settings.paths.taxonomy),
                   r(settings.scoring.calibration_file))

    @classmethod
    def in_snapshot(cls, folder: Path) -> "KnowledgeFiles":
        return cls(folder / "question_bank.csv", folder / "passages", folder / "taxonomy.yaml",
                   folder / "calibration.json")

    def digest(self) -> str:
        """Content hash; file locations do not matter."""
        parts = [("bank", self.bank), ("taxonomy", self.taxonomy), ("calibration", self.calibration)]
        parts += [(p.relative_to(self.passages).as_posix(), p)
                  for p in sorted(self.passages.rglob("*")) if p.is_file()]
        total = hashlib.sha256()
        for name, path in parts:
            content = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "absent"
            total.update(f"{name}:{content}\n".encode())
        return total.hexdigest()[:16]

    def save_snapshot(self, root: Path) -> str:
        """Copy to root/<digest> unless it is already there. Returns the digest."""
        digest = self.digest()
        target = root / digest
        if not target.exists():
            staging = root / f".{digest}.partial"
            shutil.rmtree(staging, ignore_errors=True)
            copy = self.in_snapshot(staging)
            shutil.copytree(self.passages, copy.passages)
            shutil.copy2(self.bank, copy.bank)
            shutil.copy2(self.taxonomy, copy.taxonomy)
            if self.calibration.exists():
                shutil.copy2(self.calibration, copy.calibration)
            staging.rename(target)
        return digest


def library_versions() -> dict[str, str]:
    return {name: version(name) for name in ("sentence-transformers", "transformers", "torch", "faiss-cpu", "rank-bm25")}
