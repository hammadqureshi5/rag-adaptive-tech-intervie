"""Generate SYNTHETIC inputs so every evaluation script can run without real data.

"Expert" scores here are invented by a formula. Every file has a `synthetic` column that the
scripts detect; they mark all output, and the app refuses to use a calibration fitted on it.
"""
from __future__ import annotations

import csv
import random

from app.core.settings import ROOT, load_settings
from app.retrieval.index import import_question_bank
from app.scoring.keypoint_scorer import split_units
from app.skills.taxonomy import Taxonomy

OUT = ROOT / "data" / "sample_eval"
FILLER = ["I have used this in a few projects.", "It depends on the situation.", "This is an important topic in software development.",
          "I would read the documentation first.", "My team discussed this last year."]
EXTRACTION = {
    ("cv", "../synthetic_cvs/candidate_a_junior_backend.docx"): "Python|Flask|SQL|REST API|Git|HTML",
    ("cv", "../synthetic_cvs/candidate_b_mid_frontend.pdf"): "React|TypeScript|JavaScript|CSS|Unit Testing|Node.js",
    ("cv", "../synthetic_cvs/candidate_c_senior_data.docx"): "Python|SQL|Apache Spark|Apache Airflow|Docker|Scala",
    ("jd", "../sample_jds/junior_backend.yaml"): "Python|SQL|REST API|Git|Docker|PostgreSQL",
    ("jd", "../sample_jds/mid_frontend.yaml"): "React|TypeScript|CSS|REST API|Unit Testing|Docker",
    ("jd", "../sample_jds/senior_data_engineer.yaml"): "Python|SQL|Apache Spark|Apache Airflow|Data Warehousing|Apache Kafka|Docker",
}


def write(name: str, header: list[str], rows: list[list]) -> None:
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*header, "synthetic"])
        writer.writerows([*row, 1] for row in rows)
    print(f"wrote {name} ({len(rows)} rows)")


def main() -> None:
    settings = load_settings(env={})
    rng = random.Random(settings.seed)
    taxonomy = Taxonomy.load(settings.resolve(settings.paths.taxonomy))
    bank = import_question_bank(settings.resolve(settings.paths.question_bank), taxonomy).questions
    OUT.mkdir(parents=True, exist_ok=True)

    clamp = lambda v: round(min(1.0, max(0.0, v)), 2)
    rows = []
    for person in range(30):
        ability = rng.uniform(0.1, 0.95)
        for q in rng.sample(bank, 8):
            facts = split_units(q.reference_answers[0])
            known = [f for f in facts if rng.random() < ability]
            shortened = [" ".join(w for w in f.split() if rng.random() > 0.15) for f in known]
            answer = " ".join(shortened + rng.sample(FILLER, rng.randint(0, 2))) or "I do not know."
            quality = len(known) / len(facts)
            rows.append([f"SYN{person:02d}", q.id, q.question, answer,
                         "|".join([q.reference_answers[0], ". ".join(k.text for k in q.key_points)]),
                         "|".join(k.text for k in q.key_points), "train" if person < 20 else "test",
                         clamp(quality + rng.gauss(0, 0.08)), clamp(quality + rng.gauss(0, 0.08))])
    write("scoring_dataset.csv", ["participant_id", "question_id", "question", "answer", "reference_answers", "key_points", "split",
                                  "expert_1", "expert_2"], rows)

    passages = sorted((ROOT / "data" / "passages").glob("*.md"))
    skill = {f"{p.stem}#1": p.stem.split("--")[0] for p in passages}
    write("retrieval_labels.csv", ["query_id", "query", "passage_id", "relevance"],
          [[q.id, q.question, pid, 2] for q in rng.sample(bank, 40) for pid, s in skill.items() if s == q.skill])
    write("extraction_labels.csv", ["kind", "file", "skill"],
          [[kind, file, s] for (kind, file), skills in EXTRACTION.items() for s in skills.split("|")])


if __name__ == "__main__":
    main()
