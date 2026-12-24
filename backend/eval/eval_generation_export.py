"""3a. Make questions in all four generation modes and export a blinded rating sheet.

    python -m eval.eval_generation_export --per-pair 3

Every CV is paired with every job. For each pair the first planned skills are used, and all four
modes get the same skill and tier, so ratings can be compared within a pair.

rating_sheet.csv and items.json go to the raters. key.csv links each item to its mode: keep it away from them.
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

import yaml

from app.core.logging import EventLog
from app.core.settings import ROOT
from app.generation.question_gen import QuestionService
from app.ingest.cv_extract import extract_cv
from app.ingest.jd_extract import extract_jd
from app.pipeline import Models, Services
from app.skills.matching import match_skills
from app.skills.planner import build_plan
from eval.common import DataError, arguments, start

MODES = ["hybrid", "bank_only", "generate_only", "generate_no_retrieval"]
TIER_NAMES = {1: "beginner", 2: "intermediate", 3: "advanced"}


def main(argv: list[str] | None = None) -> None:
    parser = arguments(__doc__.split("\n")[0])
    parser.add_argument("--cvs", type=Path, default=ROOT / "data" / "synthetic_cvs")
    parser.add_argument("--jobs", type=Path, default=ROOT / "data" / "sample_jds")
    parser.add_argument("--per-pair", type=int, default=3, help="skills per CV and job pair")
    parser.add_argument("--max-pairs", type=int, default=0, help="0 = all pairs")
    args = parser.parse_args(argv)
    settings, results = start("generation_export", args)
    cvs = sorted(p for p in args.cvs.iterdir() if p.suffix.lower() in (".pdf", ".docx"))
    jobs = sorted(args.jobs.glob("*.yaml"))
    if not cvs or not jobs:
        raise DataError("At least one CV and one job file are needed.")
    services = Services.build(settings, models=Models.load(settings))
    log = EventLog("generation-export", results.out / "log.jsonl")
    rng = random.Random(results.seed)

    profiles = {p: extract_cv(services.ingest_cv(p.read_bytes(), p.name).text, services.llm, services.taxonomy, log) for p in cvs}
    descriptions = {}
    for path in jobs:
        raw = yaml.safe_load(path.read_text("utf-8"))
        descriptions[path] = extract_jd(raw["title"], raw["description"], services.llm, services.taxonomy, log)
    pairs = [(cv, job) for cv in cvs for job in jobs]
    rng.shuffle(pairs)
    pairs = pairs[:args.max_pairs or None]

    items = []
    for number, (cv, job) in enumerate(pairs, start=1):
        jd = descriptions[job]
        plan = build_plan(match_skills(profiles[cv], jd, services.taxonomy, settings.skills.weight_required,
                                       settings.skills.weight_preferred), jd.seniority, settings.planner)
        for skill in [s for s in plan.skills if s.budget][:args.per_pair]:
            for mode in MODES:
                service = QuestionService(services.retriever, services.llm, settings.generation.model_copy(update={"mode": mode}))
                question = service.next_question(skill, skill.start_tier, [], f"p{number}-{skill.key}-{mode}", log)
                if question is None:
                    results.notes.append(f"No {mode} question could be made for {skill.display} (pair {number}).")
                    continue
                items.append({
                    "pair": number, "mode": mode, "source": question.source, "model": question.provenance.get("model", ""),
                    "cv": cv.name, "job": job.name, "skill": skill.display, "target_tier": skill.start_tier,
                    "job_title": jd.title, "job_context": skill.jd_context, "cv_evidence": skill.cv_evidence,
                    "question": question.text, "reference_answer": " ".join(question.reference_answers),
                    "key_points": [k.text for k in question.key_points]})
        print(f"Pair {number}/{len(pairs)} done", flush=True)
    rng.shuffle(items)
    for number, item in enumerate(items, start=1):
        item["item_id"] = f"Q{number:03d}"

    shown = ["item_id", "job_title", "skill", "job_context", "cv_evidence", "question", "reference_answer", "key_points"]
    results.out.mkdir(parents=True, exist_ok=True)
    (results.out / "items.json").write_text(json.dumps([{k: i[k] for k in shown} for i in items], indent=1, ensure_ascii=False), "utf-8")
    with (results.out / "rating_sheet.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*shown, "rater", "correctness", "relevance", "clarity", "difficulty", "factual_error", "comment"])
        writer.writerows([*(" | ".join(i[k]) if k == "key_points" else i[k] for k in shown), *[""] * 7] for i in items)
    hidden = ["item_id", "pair", "mode", "source", "model", "target_tier", "cv", "job"]
    with (results.out / "key.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(hidden)
        writer.writerows([i[k] for k in hidden] for i in items)

    results.table("generation_items", "Questions made per mode", ["Mode", "Items", "Generated", "Bank", "Fallback"],
                  [[m, *(sum(i["mode"] == m and (s is None or i["source"] == s) for i in items)
                         for s in (None, "generated", "bank", "bank_fallback"))] for m in MODES])
    results.meta["rating_set"] = True
    if settings.llm.provider == "mock":
        results.synthetic = True
        results.notes.append("Made with MockLLM, which only fills templates. Use a real model before asking experts to rate.")
    results.write()


if __name__ == "__main__":
    main()
