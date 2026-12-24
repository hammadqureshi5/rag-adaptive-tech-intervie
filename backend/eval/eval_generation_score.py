"""3b. Compare the generation modes from expert ratings.

    python -m eval.eval_generation_score --ratings ratings.csv --key key.csv

Rating columns: item_id, rater, correctness, relevance, clarity (1-5), difficulty (1-3: beginner to advanced),
factual_error (0/1). "Difficulty match" is the quadratic-weighted kappa between the tier the rater
perceived and the tier the system aimed for. Fallback questions are excluded: they come from the
bank and would be credited to the wrong mode.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np

from eval import stats
from eval.common import DataError, arguments, is_synthetic, number, read_csv, start
from eval.eval_generation_export import MODES

SCALES = ["correctness", "relevance", "clarity"]


def main(argv: list[str] | None = None) -> None:
    parser = arguments(__doc__.split("\n")[0])
    parser.add_argument("--ratings", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args(argv)
    _, results = start("generation_score", args)
    key = {r["item_id"]: r for r in read_csv(args.key, ["item_id", "pair", "mode", "source", "target_tier"])}
    rows = read_csv(args.ratings, ["item_id", "rater", *SCALES, "difficulty", "factual_error"])
    results.synthetic = is_synthetic(rows)

    ratings, fallbacks, seen = [], 0, set()
    for line, row in enumerate(rows, start=1):
        if not any(row[c] for c in (*SCALES, "difficulty", "factual_error")):
            continue  # not rated yet
        if row["item_id"] not in key:
            raise DataError(f"Row {line}: item {row['item_id']!r} is not in the key. Do both files come from the same export?")
        if (row["item_id"], row["rater"]) in seen:
            raise DataError(f"Row {line}: {row['rater'] or 'one rater'} rated {row['item_id']} twice.")
        seen.add((row["item_id"], row["rater"]))
        info = key[row["item_id"]]
        if info["source"] == "bank_fallback":
            fallbacks += 1
            continue
        ratings.append({**{s: number(row, s, line, 1, 5) for s in SCALES}, "error": number(row, "factual_error", line, 0, 1),
                        "difficulty": int(number(row, "difficulty", line, 1, 3)), "target": int(info["target_tier"]),
                        "mode": info["mode"], "pair": info["pair"], "item": row["item_id"], "rater": row["rater"]})
    if not ratings:
        raise DataError("There are no completed ratings.")

    table, plots = [], defaultdict(list)
    for mode in MODES:
        own = [r for r in ratings if r["mode"] == mode]
        if not own:
            continue
        pairs = [r["pair"] for r in own]
        line = [mode, len({r["item"] for r in own}), len(own)]
        for scale in SCALES:
            mean, low, high = stats.mean_ci([r[scale] for r in own], pairs, args.bootstrap, results.seed)
            line += [mean, low, high]
            plots[scale].append({"label": mode, "value": mean, "low": low, "high": high})
        table.append([*line, 100 * float(np.mean([r["error"] for r in own])),
                      stats.weighted_kappa([r["difficulty"] for r in own], [r["target"] for r in own], [1, 2, 3])])
    results.table("generation_ratings", "Expert ratings by generation mode (mean on a 1-5 scale, 95% CI over CV and job pairs)",
                  ["Mode", "Items", "Ratings", *(c for s in SCALES for c in (s.capitalize(), "CI low", "CI high")),
                   "% with factual errors", "Difficulty kappa"], table)
    for scale in SCALES:
        results.plot(f"{scale.capitalize()} (1-5, higher is better)", plots[scale])

    by_rater = defaultdict(dict)
    for r in ratings:
        by_rater[r["rater"]][r["item"]] = r
    names, agreement = sorted(by_rater), []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = sorted(by_rater[a].keys() & by_rater[b].keys())
            if len(both) >= 3:
                kappa = lambda s, labels: stats.weighted_kappa([int(by_rater[a][x][s]) for x in both], [int(by_rater[b][x][s]) for x in both], labels)
                agreement.append([f"{a} / {b}", len(both), *(kappa(s, range(1, 6)) for s in SCALES), kappa("difficulty", [1, 2, 3])])
    if agreement:
        results.table("generation_agreement", "Agreement between raters (quadratic-weighted kappa)",
                      ["Raters", "Shared items", "Correctness", "Relevance", "Clarity", "Difficulty"], agreement)
    else:
        results.notes.append("Agreement between raters needs at least two raters who share three or more items.")
    if fallbacks:
        results.notes.append(f"{fallbacks} ratings of fallback questions were excluded.")
    results.write()


if __name__ == "__main__":
    main()
