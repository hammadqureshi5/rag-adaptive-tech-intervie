"""Knowledge base: question-bank import, passage chunking and searchable collections."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml
from pydantic import ValidationError

from app.models.schemas import BankQuestion, KeyPoint, Passage
from app.retrieval.bm25 import BM25Index
from app.retrieval.dense import DenseIndex, Embedder
from app.skills.taxonomy import Taxonomy

REQUIRED_COLUMNS = ["id", "question", "skill", "domain", "tier", "bloom_level",
                    "reference_answers", "key_points"]


# ---- Question bank ------------------------------------------------------
@dataclass
class ImportReport:
    questions: list[BankQuestion] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _split(cell: str | None) -> list[str]:
    return [part.strip() for part in (cell or "").split("|") if part.strip()]


def import_question_bank(path: Path, taxonomy: Taxonomy) -> ImportReport:
    """Valid rows are imported; every bad row gets one readable error with its row number."""
    report = ImportReport()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        absent = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if absent:
            report.errors.append(f"missing column(s): {', '.join(absent)}")
            return report
        seen: set[str] = set()
        for number, row in enumerate(reader, start=1):
            label = f"row {number} (id={(row['id'] or '').strip() or '?'})"
            try:
                qid = (row["id"] or "").strip()
                if not qid:
                    raise ValueError("id is empty")
                if qid in seen:
                    raise ValueError("duplicate id")
                if not (row["question"] or "").strip():
                    raise ValueError("question is empty")
                skill = taxonomy.normalise(row["skill"] or "")
                if not skill.known:
                    raise ValueError(f"skill {row['skill']!r} is not in the taxonomy")
                points = _split(row["key_points"])
                weights = [float(w) for w in _split(row.get("key_point_weights"))] or [1.0] * len(points)
                if len(weights) != len(points):
                    raise ValueError(f"{len(points)} key points but {len(weights)} weights")
                report.questions.append(BankQuestion(
                    id=qid, question=row["question"].strip(), skill=skill.key,
                    domain=(row["domain"] or "").strip(), tier=row["tier"],
                    bloom_level=(row["bloom_level"] or "").strip().lower(),
                    reference_answers=_split(row["reference_answers"]),
                    key_points=[KeyPoint(text=t, weight=w) for t, w in zip(points, weights)],
                    source=(row.get("source") or "curated").strip()))
                seen.add(qid)
            except ValidationError as exc:
                issues = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
                report.errors.append(f"{label}: {issues}")
            except ValueError as exc:
                report.errors.append(f"{label}: {exc}")
    return report


def save_question_bank(path: Path, questions: list[BankQuestion]) -> None:
    """Write the whole bank, replacing the file atomically."""
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*REQUIRED_COLUMNS, "key_point_weights", "source"])
        for q in questions:
            writer.writerow([q.id, q.question, q.skill, q.domain, q.tier, q.bloom_level,
                             "|".join(q.reference_answers), "|".join(k.text for k in q.key_points),
                             "|".join(f"{k.weight:g}" for k in q.key_points), q.source])
    temporary.replace(path)


# ---- Passages -----------------------------------------------------------
def chunk_text(text: str, size: int, overlap: int, count: Callable[[str], int]) -> list[str]:
    """Greedy word-boundary chunks of at most `size` tokens, repeating ~`overlap` tokens."""
    words = re.findall(r"\S+\s*", text)
    costs = [max(1, count(w)) for w in words]
    chunks, start = [], 0
    while start < len(words):
        end, used = start, 0
        while end < len(words) and (end == start or used + costs[end] <= size):
            used += costs[end]
            end += 1
        chunks.append("".join(words[start:end]).strip())
        if end == len(words):
            break
        back, repeated = end, 0
        while back - 1 > start and repeated + costs[back - 1] <= overlap:
            back -= 1
            repeated += costs[back]
        start = back
    return chunks


def load_passages(folder: Path, taxonomy: Taxonomy, size: int, overlap: int,
                  count: Callable[[str], int]) -> list[Passage]:
    """.md/.txt/.pdf files. Skill comes from front-matter, else from 'skill--topic.ext'."""
    passages = []
    for path in sorted(p for p in folder.rglob("*") if p.suffix.lower() in {".md", ".txt", ".pdf"}):
        if path.suffix.lower() == ".pdf":
            import pymupdf

            with pymupdf.open(path) as doc:
                text = "\n".join(page.get_text("text") for page in doc)
        else:
            text = path.read_text("utf-8-sig")
        meta: dict = {}
        front = re.match(r"---\s*\n(.*?)\n---\s*\n", text, re.S)
        if front:
            meta = yaml.safe_load(front.group(1)) or {}
            text = text[front.end():]
        skill = taxonomy.normalise(str(meta.get("skill") or path.stem.split("--")[0]))
        for number, chunk in enumerate(chunk_text(text.strip(), size, overlap, count), start=1):
            passages.append(Passage(id=f"{path.stem}#{number}", text=chunk, skill=skill.key,
                                    source=path.relative_to(folder).as_posix(),
                                    title=str(meta.get("title", path.stem)), tier=meta.get("tier")))
    return passages


# ---- Searchable collections ---------------------------------------------
class Collection:
    """Documents with one BM25 and one dense index over the same texts."""

    def __init__(self, items: list, text_of: Callable, embedder: Embedder):
        self.items = {item.id: item for item in items}
        if len(self.items) != len(items):
            raise ValueError("duplicate document ids")
        ids, texts = list(self.items), [text_of(i) for i in items]
        self.bm25 = BM25Index(ids, texts)
        self.dense = DenseIndex(ids, texts, embedder)

    def ids_where(self, predicate: Callable) -> set[str]:
        return {i for i, item in self.items.items() if predicate(item)}


@dataclass
class KnowledgeBase:
    questions: Collection
    passages: Collection

    @classmethod
    def build(cls, questions: list[BankQuestion], passages: list[Passage],
              embedder: Embedder) -> "KnowledgeBase":
        return cls(
            Collection(questions, lambda q: f"{q.question} {' '.join(k.text for k in q.key_points)}", embedder),
            Collection(passages, lambda p: f"{p.title}. {p.text}", embedder))
