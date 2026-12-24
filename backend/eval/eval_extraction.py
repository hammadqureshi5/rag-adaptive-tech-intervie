"""4. Precision, recall and F1 of skill extraction from CVs and job descriptions.

    python -m eval.eval_extraction --labels ../data/extraction_labels.csv

Columns: kind (cv or jd), file (relative to the label file's folder), skill. One row per skill an expert found.
Both sides are normalised with the taxonomy first, so "ReactJS" and "React" count as the same skill.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

from app.core.settings import ROOT
from app.ingest.cv_extract import PIIDetectedError, extract_cv
from app.ingest.jd_extract import extract_jd
from app.pipeline import Models, Services
from eval import stats
from eval.common import DataError, arguments, is_synthetic, read_csv, start


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, 2 * p * r / (p + r) if p + r else 0.0


def main(argv: list[str] | None = None) -> None:
    parser = arguments(__doc__.split("\n")[0])
    parser.add_argument("--labels", type=Path, default=ROOT / "data" / "extraction_labels.csv")
    args = parser.parse_args(argv)
    settings, results = start("extraction", args)
    rows = read_csv(args.labels, ["kind", "file", "skill"])
    results.synthetic = is_synthetic(rows)
    services = Services.build(settings, models=Models.load(settings))
    key = lambda name: services.taxonomy.normalise(name).key

    truth: dict[tuple[str, str], set[str]] = {}
    for line, row in enumerate(rows, start=1):
        if row["kind"] not in ("cv", "jd"):
            raise DataError(f"Row {line}: kind must be 'cv' or 'jd'.")
        truth.setdefault((row["kind"], row["file"]), set()).add(key(row["skill"]))
    documents = []
    for (kind, name), expected in truth.items():
        path = args.labels.parent / name
        if not path.exists():
            raise DataError(f"Labelled file not found: {path}")
        if kind == "cv":
            try:
                found = {key(s.name) for s in extract_cv(services.ingest_cv(path.read_bytes(), path.name).text, services.llm, services.taxonomy).skills}
            except PIIDetectedError as exc:
                raise DataError(f"{name}: {exc}") from exc
        else:
            raw = yaml.safe_load(path.read_text("utf-8"))
            jd = extract_jd(raw["title"], raw["description"], services.llm, services.taxonomy)
            found = {key(s.name) for s in [*jd.required_skills, *jd.preferred_skills]}
        documents.append({"kind": kind, "file": path.name, "tp": len(found & expected), "fp": len(found - expected),
                          "fn": len(expected - found), "extra": sorted(found - expected), "missed": sorted(expected - found)})
        print(f"{path.name} done", flush=True)

    table, plot = [], []
    for kind, label in (("cv", "CVs"), ("jd", "Job descriptions")):
        own = [d for d in documents if d["kind"] == kind]
        if not own:
            continue
        counts = np.array([[d["tp"], d["fp"], d["fn"]] for d in own])
        micro = prf(*counts.sum(axis=0))
        samples = stats.cluster_samples([d["file"] for d in own], args.bootstrap, results.seed)
        low, high = stats.interval([prf(*counts[s].sum(axis=0))[2] for s in samples])
        table.append([label, len(own), *micro, low, high, float(np.mean([prf(*c)[2] for c in counts]))])
        plot.append({"label": label, "value": micro[2], "low": low, "high": high})
    results.table("extraction_metrics", "Skill extraction against expert labels",
                  ["Documents", "Count", "Precision", "Recall", "F1", "F1 CI low", "F1 CI high", "Macro-F1 per document"], table)
    results.table("extraction_errors", "Differences per document", ["File", "Correct", "Extra", "Missed"],
                  [[d["file"], d["tp"], ", ".join(d["extra"]), ", ".join(d["missed"])] for d in documents])
    results.plot("F1 (higher is better)", plot)
    results.notes.append(f"Model: {settings.llm.provider}." + (
        " MockLLM matches keywords from the taxonomy; this is not an LLM result." if settings.llm.provider == "mock" else ""))
    results.synthetic |= settings.llm.provider == "mock"
    results.write()


if __name__ == "__main__":
    main()
