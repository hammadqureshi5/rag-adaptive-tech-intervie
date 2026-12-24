"""Admin endpoints: question bank, generated-question review, passages, taxonomy, settings.

The CSV, passage and YAML files stay the source of truth, so they can be versioned in git
and are exactly what the evaluation scripts read.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from sqlmodel import select

from app import workflow
from app.api.deps import RuntimeDep, require_admin
from app.api.uploads import read_upload
from app.core.db import GeneratedRow, SurveyRow
from app.core.runtime import LOCKED_SECTIONS, SettingsError
from app.llm.base import LLMCallError, LLMOutputError, render_prompt, wrap_data
from app.models.schemas import BankQuestion, CVProfile, Passage
from app.retrieval.index import import_question_bank, save_question_bank
from app.skills.taxonomy import Taxonomy

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class Login(BaseModel):
    password: str = Field(max_length=200)


@auth_router.post("/login")
def login(body: Login, request: Request) -> dict[str, str]:
    token = request.app.state.auth.login(body.password)
    if token is None:
        raise HTTPException(401, "Wrong password.")
    return {"token": token}


# ---- Question bank ----
def _bank(rt) -> dict[str, BankQuestion]:
    return dict(rt.current.kb.questions.items)


def _save_bank(rt, questions: dict[str, BankQuestion]) -> None:
    save_question_bank(rt.files.bank, list(questions.values()))
    rt.reload()


def _checked(rt, question: BankQuestion) -> BankQuestion:
    skill = rt.current.taxonomy.normalise(question.skill)
    if not skill.known:
        raise HTTPException(422, f"Skill '{question.skill}' is not in the taxonomy.")
    texts = [question.id, *question.reference_answers, *(k.text for k in question.key_points)]
    if any("|" in t for t in texts):
        raise HTTPException(422, "The character | is reserved as a separator.")
    if not question.question.strip() or not all(t.strip() for t in texts):
        raise HTTPException(422, "Question, reference answers and key points cannot be empty.")
    return question.model_copy(update={"skill": skill.key,
                                       "domain": question.domain or rt.current.taxonomy.entries[skill.key]["domain"]})


@router.get("/questions", response_model=list[BankQuestion])
def list_questions(rt: RuntimeDep, skill: str | None = None, tier: int | None = None, source: str | None = None):
    return [q for q in _bank(rt).values() if (skill is None or q.skill == skill)
            and (tier is None or q.tier == tier) and (source is None or q.source == source)]


@router.post("/questions", response_model=BankQuestion, status_code=201)
def add_question(body: BankQuestion, rt: RuntimeDep):
    with rt.edit_lock:
        bank = _bank(rt)
        if body.id in bank:
            raise HTTPException(409, f"A question with id '{body.id}' already exists.")
        question = _checked(rt, body)
        _save_bank(rt, {**bank, question.id: question})
    return question


@router.put("/questions/{question_id}", response_model=BankQuestion)
def edit_question(question_id: str, body: BankQuestion, rt: RuntimeDep):
    with rt.edit_lock:
        bank = _bank(rt)
        if question_id not in bank:
            raise HTTPException(404, "Question not found.")
        question = _checked(rt, body.model_copy(update={"id": question_id}))
        _save_bank(rt, {**bank, question_id: question})
    return question


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: str, rt: RuntimeDep) -> None:
    with rt.edit_lock:
        bank = _bank(rt)
        if bank.pop(question_id, None) is None:
            raise HTTPException(404, "Question not found.")
        _save_bank(rt, bank)


@router.post("/questions/import")
def import_questions(file: UploadFile, rt: RuntimeDep, dry_run: bool = True) -> dict[str, Any]:
    """Validate a CSV; with dry_run=false also add its valid rows. Existing ids are never overwritten."""
    data = read_upload(file, 10, {".csv"})
    with tempfile.TemporaryDirectory() as folder, rt.edit_lock:
        path = Path(folder) / "upload.csv"
        path.write_bytes(data)
        try:
            report = import_question_bank(path, rt.current.taxonomy)
        except UnicodeDecodeError:
            raise HTTPException(422, "The CSV must be saved as UTF-8.") from None
        bank = _bank(rt)
        errors = report.errors + [f"id={q.id}: already in the bank" for q in report.questions if q.id in bank]
        new = {q.id: q for q in report.questions if q.id not in bank}
        if new and not dry_run:
            _save_bank(rt, {**bank, **new})
    return {"valid": len(new), "imported": 0 if dry_run else len(new), "errors": errors}


# ---- Generated questions awaiting expert review ----
@router.get("/generated")
def list_generated(rt: RuntimeDep, status: str = "pending") -> list[dict[str, Any]]:
    with rt.db() as db:
        rows = db.exec(select(GeneratedRow).where(GeneratedRow.status == status)
                       .order_by(GeneratedRow.created_at)).all()
    return [r.model_dump() for r in rows]


class Review(BaseModel):
    """`question` may carry the expert's corrected version."""
    question: BankQuestion | None = None


def _pending(db, question_id: str) -> GeneratedRow:
    row = db.get(GeneratedRow, question_id)
    if row is None:
        raise HTTPException(404, "Question not found.")
    if row.status != "pending":
        raise HTTPException(409, f"This question was already {row.status}.")
    return row


@router.post("/generated/{question_id}/approve", response_model=BankQuestion)
def approve(question_id: str, body: Review, rt: RuntimeDep):
    """Promote into the bank. Check first that the text gives nothing away about the candidate."""
    with rt.edit_lock, rt.db() as db:
        row = _pending(db, question_id)
        p = row.payload
        question = body.question or BankQuestion(
            id=question_id, question=p["text"], skill=p["skill"], domain="", tier=p["tier"],
            bloom_level=p["bloom_level"], reference_answers=p["reference_answers"],
            # Passage citations stay in the generated_question table; the bank CSV has no column for them.
            key_points=[{"text": k["text"], "weight": k["weight"]} for k in p["key_points"]])
        question = _checked(rt, question.model_copy(update={"id": f"gen-{question_id}", "source": "generated"}))
        _save_bank(rt, {**_bank(rt), question.id: question})
        row.status = "approved"
        db.add(row)
        db.commit()
    return question


@router.post("/generated/{question_id}/reject", status_code=204)
def reject(question_id: str, rt: RuntimeDep) -> None:
    with rt.db() as db:
        row = _pending(db, question_id)
        row.status = "rejected"
        db.add(row)
        db.commit()


# ---- Candidate survey ----
@router.get("/surveys")
def list_surveys(rt: RuntimeDep) -> list[dict[str, Any]]:
    with rt.db() as db:
        return [r.model_dump() for r in db.exec(select(SurveyRow).order_by(SurveyRow.created_at)).all()]


# ---- Passages ----
@router.get("/passages", response_model=list[Passage])
def list_passages(rt: RuntimeDep, skill: str | None = None):
    """The indexed chunks. Newly uploaded files appear after a re-index."""
    return [p for p in rt.current.kb.passages.items.values() if skill is None or p.skill == skill]


@router.post("/passages", status_code=201)
def upload_passage(rt: RuntimeDep, file: Annotated[UploadFile, File()], skill: Annotated[str, Form()],
                   title: Annotated[str, Form(max_length=200)] = "",
                   tier: Annotated[int | None, Form(ge=1, le=3)] = None) -> dict[str, str]:
    data = read_upload(file, 20, {".md", ".txt", ".pdf"})
    found = rt.current.taxonomy.normalise(skill)
    if not found.known:
        raise HTTPException(422, f"Skill '{skill}' is not in the taxonomy.")
    original = Path(file.filename)
    stem = re.sub(r"[^\w-]+", "-", original.stem.split("--")[-1]).strip("-") or "passage"
    name = f"{found.key}--{stem}{original.suffix.lower()}"
    with rt.edit_lock:
        target = rt.files.passages / name
        if target.exists():
            raise HTTPException(409, f"A passage file named '{name}' already exists.")
        if original.suffix.lower() != ".pdf":
            try:
                body = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise HTTPException(422, "The file must be saved as UTF-8.") from None
            body = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", body.replace("\r\n", "\n"), flags=re.S)
            clean_title = re.sub(r"[\"\\\n]", " ", title or stem)
            meta = f'---\nskill: {found.key}\ntitle: "{clean_title}"\n' + (f"tier: {tier}\n" if tier else "")
            data = f"{meta}---\n{body}".encode()
        target.write_bytes(data)
    return {"file": name}


@router.delete("/passages/{name}", status_code=204)
def delete_passage(name: str, rt: RuntimeDep) -> None:
    """Delete a passage file. The index changes at the next re-index."""
    with rt.edit_lock:
        files = {p.name: p for p in rt.files.passages.iterdir() if p.is_file()}
        if name not in files:
            raise HTTPException(404, "Passage file not found.")
        files[name].unlink()


def _reindex(rt) -> None:
    try:
        rt.reload()
        rt.reindex_status = {"state": "done", "error": None, "passages": len(rt.current.kb.passages.items),
                             "questions": len(rt.current.kb.questions.items)}
    except Exception as exc:
        workflow.logger.exception("re-index failed")
        rt.reindex_status = {"state": "failed", "error": str(exc)}


@router.post("/reindex", status_code=202)
def reindex(rt: RuntimeDep, tasks: BackgroundTasks) -> dict[str, Any]:
    if rt.reindex_status["state"] == "running":
        raise HTTPException(409, "Re-indexing is already running.")
    rt.reindex_status = {"state": "running", "error": None}
    tasks.add_task(_reindex, rt)
    return rt.reindex_status


@router.get("/reindex")
def reindex_status(rt: RuntimeDep) -> dict[str, Any]:
    return rt.reindex_status


# ---- Taxonomy ----
class TaxonomyEntry(BaseModel):
    display: str = Field(min_length=1, max_length=60)
    aliases: list[Annotated[str, Field(min_length=1, max_length=60)]] = []
    domain: str = Field(min_length=1, max_length=40)


@router.get("/taxonomy")
def get_taxonomy(rt: RuntimeDep) -> dict[str, TaxonomyEntry]:
    return rt.current.taxonomy.entries


def _edit_taxonomy(rt, change) -> None:
    yaml = YAML()
    yaml.width = 4096
    path = rt.files.taxonomy
    raw = yaml.load(path.read_text("utf-8"))
    change(raw)
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.dump(raw, handle)
        try:
            Taxonomy.load(temporary)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    rt.reload()


@router.put("/taxonomy/{key}")
def put_skill(key: str, body: TaxonomyEntry, rt: RuntimeDep) -> TaxonomyEntry:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
        raise HTTPException(422, "Use lower-case letters, digits and underscores for the key.")

    def change(raw):
        entry = CommentedMap(body.model_dump())
        entry.fa.set_flow_style()
        raw[key] = entry

    with rt.edit_lock:
        _edit_taxonomy(rt, change)
    return body


@router.delete("/taxonomy/{key}", status_code=204)
def delete_skill(key: str, rt: RuntimeDep) -> None:
    with rt.edit_lock:
        kb = rt.current.kb
        if key not in rt.current.taxonomy.entries:
            raise HTTPException(404, "Skill not found.")
        if any(i.skill == key for i in [*kb.questions.items.values(), *kb.passages.items.values()]):
            raise HTTPException(409, "This skill still has questions or passages.")
        _edit_taxonomy(rt, lambda raw: raw.pop(key))


# ---- Settings ----
@router.post("/test-model")
def test_model(rt: RuntimeDep) -> dict[str, Any]:
    """Send one short synthetic CV to the configured model and report what came back."""
    prompt = render_prompt("cv_extraction", cv=wrap_data(
        "cv_data", "SYNTHETIC TEST CV\nPython: advanced, 5 years. Built web services.\nDocker: beginner."))
    try:
        result = rt.current.llm.generate_json(prompt, CVProfile)
    except (LLMCallError, LLMOutputError) as exc:
        return {"ok": False, "provider": rt.settings.llm.provider, "message": str(exc)}
    return {"ok": True, "provider": rt.settings.llm.provider, "model": result.raw.model, "latency_s": result.latency_s,
            "input_tokens": result.raw.input_tokens, "output_tokens": result.raw.output_tokens,
            "repaired": result.repaired, "skills": [s.name for s in result.data.skills]}


@router.get("/settings")
def get_settings(rt: RuntimeDep) -> dict[str, Any]:
    return {"values": rt.settings.model_dump(mode="json"), "locked": sorted(LOCKED_SECTIONS),
            "calibrated": rt.current.scorer.calibrated}


@router.patch("/settings")
def patch_settings(body: dict[str, Any], rt: RuntimeDep) -> dict[str, Any]:
    """Partial update, e.g. {"adaptive": {"alpha": 0.3}}. Affects interviews prepared afterwards."""
    try:
        rt.update_settings(body)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from exc
    except SettingsError as exc:
        raise HTTPException(422, str(exc)) from exc
    return get_settings(rt)
