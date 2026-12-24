"""Research workspace: evaluation runs, blinded expert ratings and calibration.

Evaluations run as separate processes (exactly the documented command line), one at a time.
The application itself never imports the evaluation code.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import func, select

from app.api.deps import RuntimeDep, require_admin
from app.api.uploads import read_upload
from app.core.db import RatingRow
from app.core.runtime import Runtime
from app.core.settings import ROOT

router = APIRouter(prefix="/api/research", tags=["research"], dependencies=[Depends(require_admin)])

# script -> (module, title, description, required data file, flag for that file)
SCRIPTS: dict[str, dict[str, Any]] = {
    "scoring": {"module": "eval.eval_scoring", "title": "Scoring agreement", "file": "scoring_dataset.csv", "flag": "--data",
                "description": "Compares SBERT key-point scores and the baselines with expert scores, and fits the calibration."},
    "retrieval": {"module": "eval.eval_retrieval", "title": "Retrieval quality", "file": "retrieval_labels.csv", "flag": "--data",
                  "description": "Recall and nDCG of each retrieval stage against expert relevance labels."},
    "extraction": {"module": "eval.eval_extraction", "title": "Skill extraction", "file": "extraction_labels.csv", "flag": "--labels",
                   "description": "Precision, recall and F1 of the skills found in CVs and job descriptions."},
    "generation_export": {"module": "eval.eval_generation_export", "title": "Make questions to rate", "file": None, "flag": None,
                          "description": "Writes questions in all four generation modes, shuffled and blinded, for experts to rate."},
    "generation_score": {"module": "eval.eval_generation_score", "title": "Question ratings", "file": None, "flag": None,
                         "description": "Compares the generation modes using the experts' ratings."},
    "adaptive": {"module": "eval.eval_adaptive", "title": "Adaptive behaviour", "file": "judgements.csv", "flag": "--judgements",
                 "description": "Stability of the skill estimates in real interviews, and a simulation with candidates of known ability."},
}
OPTIONAL_DATA = {"adaptive"}
DATA_FILES = [s["file"] for s in SCRIPTS.values() if s["file"]]


class RunRequest(BaseModel):
    script: Literal["scoring", "retrieval", "extraction", "generation_export", "generation_score", "adaptive"]
    use_sample: bool = False
    expert_max: float = Field(default=1.0, gt=0, le=1000)
    calibration: Literal["isotonic", "linear"] = "isotonic"
    with_bert: bool = False
    llm_judge: bool = False
    per_pair: int = Field(default=3, ge=1, le=12)
    simulate: int = Field(default=400, ge=0, le=5000)
    seniority: Literal["intern", "junior", "mid", "senior", "lead"] = "mid"
    rating_set: str | None = None


class RunManager:
    """Starts one evaluation at a time and keeps its status in <run folder>/run.json."""

    def __init__(self, rt: Runtime):
        self._rt = rt
        self.root = rt.settings.resolve(rt.settings.paths.evaluation_results)
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._cancelled = False
        for run in self.all():
            if run["status"] == "running":  # the server stopped while it ran
                self._save(run["id"], {**run, "status": "failed", "error": "Interrupted by a server restart."})

    def folder(self, run_id: str) -> Path:
        folder = self.root / run_id
        if not re.fullmatch(r"[a-z_]+-\d{8}-\d{6}", run_id) or not (folder / "run.json").exists():
            raise HTTPException(404, "Run not found.")
        return folder

    def _save(self, run_id: str, run: dict) -> None:
        temporary = self.root / run_id / "run.tmp"
        temporary.write_text(json.dumps(run), "utf-8")
        temporary.replace(self.root / run_id / "run.json")

    def all(self) -> list[dict]:
        runs = [json.loads(p.read_text("utf-8")) for p in self.root.glob("*/run.json")]
        return sorted(runs, key=lambda r: r["started_at"], reverse=True)

    def start(self, request: RunRequest) -> dict:
        spec = SCRIPTS[request.script]
        with self._lock:
            if self._process and self._process.poll() is None:
                raise HTTPException(409, "Another evaluation is still running.")
            started = datetime.now(timezone.utc)
            run_id = f"{request.script}-{started:%Y%m%d-%H%M%S}"
            folder = self.root / run_id
            if folder.exists():
                raise HTTPException(409, "Please wait a second before starting another run.")
            arguments = self._arguments(request, spec)
            folder.mkdir(parents=True)
            try:
                if request.script == "generation_score":
                    source = self.folder(request.rating_set)
                    (folder / "ratings.csv").write_bytes(ratings_csv(self._rt, request.rating_set))
                    arguments += ["--ratings", str(folder / "ratings.csv"), "--key", str(source / "key.csv")]
                run = {"id": run_id, "script": request.script, "status": "running", "error": None, "started_at": started.isoformat(),
                       "finished_at": None, "options": request.model_dump(exclude_defaults=True)}
                self._save(run_id, run)
                command = [sys.executable, "-m", spec["module"], *arguments, "--out", str(folder)]
                self._cancelled = False
                with (folder / "output.log").open("w", encoding="utf-8") as log:
                    self._process = subprocess.Popen(
                        command, cwd=ROOT / "backend", stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                        env={**os.environ, "PYTHONUTF8": "1", "PYTHONWARNINGS": "ignore", "HF_HUB_DISABLE_PROGRESS_BARS": "1",
                             "TQDM_DISABLE": "1", "INTERVIEW_SETTINGS": str(self._rt.settings_path)})
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            threading.Thread(target=self._wait, args=(run, self._process), daemon=True).start()
            return run

    def _arguments(self, request: RunRequest, spec: dict) -> list[str]:
        arguments: list[str] = []
        if spec["file"]:
            folder = ROOT / "data" / "sample_eval" if request.use_sample else self._rt.settings.resolve(self._rt.settings.paths.evaluation_data)
            path = folder / spec["file"]
            if path.exists():
                arguments += [spec["flag"], str(path)]
            elif request.script not in OPTIONAL_DATA:
                raise HTTPException(422, f"{spec['file']} has not been uploaded yet.")
        if request.script == "scoring":
            arguments += ["--expert-max", str(request.expert_max), "--calibration", request.calibration]
            arguments += ["--with-bert"] * request.with_bert + ["--llm-judge"] * request.llm_judge
        elif request.script == "generation_export":
            arguments += ["--per-pair", str(request.per_pair)]
        elif request.script == "generation_score":
            if not request.rating_set:
                raise HTTPException(422, "Choose a set of rated questions.")
            self.folder(request.rating_set)
        elif request.script == "adaptive":
            arguments += ["--simulate", str(request.simulate), "--seniority", request.seniority]
        return arguments

    def _wait(self, run: dict, process: subprocess.Popen) -> None:
        code = process.wait()
        folder = self.root / run["id"]
        run = {**run, "finished_at": datetime.now(timezone.utc).isoformat()}
        if self._cancelled:
            run.update(status="cancelled")
        elif code == 0 and (folder / "summary.json").exists():
            run.update(status="completed")
        else:
            lines = [l for l in (folder / "output.log").read_text("utf-8", errors="replace").splitlines() if l.strip()]
            run.update(status="failed", error=lines[-1][:500] if lines else f"The script stopped with code {code}.")
        self._save(run["id"], run)

    def cancel(self) -> None:
        with self._lock:
            if self._process and self._process.poll() is None:
                self._cancelled = True
                self._process.kill()
                self._process.wait(timeout=10)


def _runs(request: Request) -> RunManager:
    return request.app.state.runs


RunsDep = Annotated[RunManager, Depends(_runs)]


# ---- Data files ----
@router.get("/scripts")
def list_scripts(rt: RuntimeDep) -> list[dict[str, Any]]:
    folder = rt.settings.resolve(rt.settings.paths.evaluation_data)
    return [{"key": key, "title": s["title"], "description": s["description"], "file": s["file"],
             "file_optional": key in OPTIONAL_DATA, "has_file": bool(s["file"]) and (folder / s["file"]).exists(),
             "has_sample": bool(s["file"]) and (ROOT / "data" / "sample_eval" / s["file"]).exists()} for key, s in SCRIPTS.items()]


@router.post("/data/{name}", status_code=201)
def upload_data(name: str, file: UploadFile, rt: RuntimeDep) -> dict[str, int]:
    """Replace one of the known data files. Its contents are checked when the evaluation runs."""
    if name not in DATA_FILES:
        raise HTTPException(404, "Unknown data file.")
    data = read_upload(file, 50, {".csv"})
    try:
        rows = sum(1 for _ in csv.reader(io.StringIO(data.decode("utf-8-sig")))) - 1
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(422, "The file must be a CSV saved as UTF-8.") from None
    target = rt.settings.resolve(rt.settings.paths.evaluation_data) / name
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(target)
    return {"rows": rows}


# ---- Runs ----
@router.get("/runs")
def list_runs(runs: RunsDep) -> list[dict[str, Any]]:
    return runs.all()


@router.post("/runs", status_code=202)
def start_run(body: RunRequest, runs: RunsDep) -> dict[str, Any]:
    return runs.start(body)


@router.get("/runs/{run_id}")
def get_run(run_id: str, runs: RunsDep) -> dict[str, Any]:
    folder = runs.folder(run_id)
    run = json.loads((folder / "run.json").read_text("utf-8"))
    log = folder / "output.log"
    summary = folder / "summary.json"
    return {**run, "log": log.read_text("utf-8", errors="replace")[-6000:] if log.exists() else "",
            "summary": json.loads(summary.read_text("utf-8")) if run["status"] == "completed" else None,
            "files": sorted(p.name for p in folder.iterdir() if p.suffix in (".csv", ".tex")),
            "has_calibration": (folder / "calibration.json").exists()}


@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str, runs: RunsDep) -> dict[str, str]:
    if json.loads((runs.folder(run_id) / "run.json").read_text("utf-8"))["status"] != "running":
        raise HTTPException(409, "This run has already finished.")
    runs.cancel()
    return {"status": "cancelled"}


@router.get("/runs/{run_id}/files/{name}")
def download_file(run_id: str, name: str, runs: RunsDep) -> FileResponse:
    files = {p.name: p for p in runs.folder(run_id).iterdir() if p.suffix in (".csv", ".tex")}
    if name not in files:
        raise HTTPException(404, "File not found.")
    return FileResponse(files[name], filename=f"{run_id}-{name}")


# ---- Calibration ----
@router.post("/runs/{run_id}/use-calibration")
def use_calibration(run_id: str, runs: RunsDep, rt: RuntimeDep) -> dict[str, bool]:
    """Score future interviews with this run's calibration. Never allowed for synthetic data."""
    folder = runs.folder(run_id)
    source, summary = folder / "calibration.json", folder / "summary.json"
    if not source.exists() or not summary.exists():
        raise HTTPException(409, "This run did not produce a calibration.")
    if json.loads(summary.read_text("utf-8"))["synthetic"]:
        raise HTTPException(409, "This calibration was fitted on synthetic sample data, so it cannot be used for interviews.")
    with rt.edit_lock:
        shutil.copyfile(source, rt.files.calibration)
        rt.reload()
    return {"calibrated": rt.current.scorer.calibrated}


@router.delete("/calibration", status_code=204)
def remove_calibration(rt: RuntimeDep) -> None:
    with rt.edit_lock:
        rt.files.calibration.unlink(missing_ok=True)
        rt.reload()


# ---- Expert ratings ----
Five = Annotated[int, Field(ge=1, le=5)]
RATING_FIELDS = ["correctness", "relevance", "clarity", "difficulty", "factual_error", "comment"]


class Rating(BaseModel):
    rater: str = Field(min_length=1, max_length=40)
    correctness: Five
    relevance: Five
    clarity: Five
    difficulty: Annotated[int, Field(ge=1, le=3)]
    factual_error: bool
    comment: str = Field(default="", max_length=2000)


def _items(runs: RunManager, set_id: str) -> list[dict[str, Any]]:
    path = runs.folder(set_id) / "items.json"
    if not path.exists():
        raise HTTPException(404, "This run has no questions to rate.")
    return json.loads(path.read_text("utf-8"))


def ratings_csv(rt: Runtime, set_id: str) -> bytes:
    with rt.db() as db:
        rows = db.exec(select(RatingRow).where(RatingRow.set_id == set_id).order_by(RatingRow.rater, RatingRow.item_id)).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["item_id", "rater", *RATING_FIELDS])
    writer.writerows([r.item_id, r.rater, *(int(v) if isinstance(v := getattr(r, f), bool) else v for f in RATING_FIELDS)] for r in rows)
    return buffer.getvalue().encode("utf-8-sig")


@router.get("/rating-sets")
def list_rating_sets(runs: RunsDep, rt: RuntimeDep) -> list[dict[str, Any]]:
    with rt.db() as db:
        counts = db.exec(select(RatingRow.set_id, RatingRow.rater, func.count()).group_by(RatingRow.set_id, RatingRow.rater)).all()
    return [{"id": r["id"], "created_at": r["started_at"], "items": len(_items(runs, r["id"])),
             "raters": {rater: n for set_id, rater, n in counts if set_id == r["id"]}}
            for r in runs.all() if r["script"] == "generation_export" and r["status"] == "completed"]


@router.get("/rating-sets/{set_id}/items")
def rating_items(set_id: str, rater: str, runs: RunsDep, rt: RuntimeDep) -> list[dict[str, Any]]:
    """The blinded questions with this rater's own ratings. Never says which mode made a question."""
    items = _items(runs, set_id)
    with rt.db() as db:
        own = {r.item_id: r for r in db.exec(select(RatingRow).where(RatingRow.set_id == set_id, RatingRow.rater == rater)).all()}
    return [{**i, "rating": {f: getattr(own[i["item_id"]], f) for f in RATING_FIELDS} if i["item_id"] in own else None} for i in items]


@router.put("/rating-sets/{set_id}/items/{item_id}", status_code=204)
def save_rating(set_id: str, item_id: str, body: Rating, runs: RunsDep, rt: RuntimeDep) -> None:
    if item_id not in {i["item_id"] for i in _items(runs, set_id)}:
        raise HTTPException(404, "Question not found.")
    with rt.db() as db:
        db.merge(RatingRow(set_id=set_id, item_id=item_id, **{**body.model_dump(), "rater": body.rater.strip()}))
        db.commit()


@router.get("/rating-sets/{set_id}/ratings.csv")
def export_ratings(set_id: str, runs: RunsDep, rt: RuntimeDep) -> Response:
    runs.folder(set_id)
    return Response(ratings_csv(rt, set_id), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{set_id}-ratings.csv"'})


@router.post("/rating-sets/{set_id}/import")
def import_ratings(set_id: str, file: UploadFile, runs: RunsDep, rt: RuntimeDep) -> dict[str, Any]:
    """Load a filled-in rating_sheet.csv, so experts can rate without an account here."""
    known = {i["item_id"] for i in _items(runs, set_id)}
    try:
        reader = csv.DictReader(io.StringIO(read_upload(file, 20, {".csv"}).decode("utf-8-sig")))
    except UnicodeDecodeError:
        raise HTTPException(422, "The file must be saved as UTF-8 CSV.") from None
    missing = [c for c in ("item_id", "rater", *RATING_FIELDS[:-1]) if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(422, f"Missing column(s): {', '.join(missing)}")
    imported, errors = 0, []
    with rt.db() as db:
        for number, row in enumerate(reader, start=1):
            if not any((row.get(f) or "").strip() for f in RATING_FIELDS[:-1]):
                continue
            try:
                if row["item_id"] not in known:
                    raise ValueError(f"unknown item {row['item_id']!r}")
                rating = Rating.model_validate({"rater": (row["rater"] or "").strip(), "comment": row.get("comment") or "",
                                                **{f: (row[f] or "").strip() for f in RATING_FIELDS[:-1]}})
                db.merge(RatingRow(set_id=set_id, item_id=row["item_id"], **rating.model_dump()))
                imported += 1
            except ValidationError as exc:
                errors.append(f"row {number}: " + "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors()))
            except ValueError as exc:
                errors.append(f"row {number}: {exc}")
        db.commit()
    return {"imported": imported, "errors": errors}
