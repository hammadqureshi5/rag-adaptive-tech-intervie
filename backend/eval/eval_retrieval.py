"""2. Retrieval quality of each stage, from expert relevance labels.

    python -m eval.eval_retrieval --data ../data/retrieval_labels.csv

Columns: query_id, query, passage_id, relevance (0 = not relevant up to 3 = fully relevant).
Unlabelled passages count as not relevant. The whole corpus is searched, without the skill
filter the live system adds, because with a filter few wrong passages could be retrieved.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.settings import ROOT
from app.pipeline import Models, Services
from app.retrieval.fusion import reciprocal_rank_fusion
from eval import stats
from eval.common import DataError, arguments, is_synthetic, number, read_csv, start

CUTOFFS = (1, 3, 5, 10)


def main(argv: list[str] | None = None) -> None:
    parser = arguments(__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "retrieval_labels.csv")
    args = parser.parse_args(argv)
    settings, results = start("retrieval", args)
    rows = read_csv(args.data, ["query_id", "query", "passage_id", "relevance"])
    results.synthetic = is_synthetic(rows)
    services = Services.build(settings, models=Models.load(settings))
    corpus, cfg = services.kb.passages, settings.retrieval

    queries: dict[str, str] = {}
    labels: dict[str, dict[str, float]] = {}
    for line, row in enumerate(rows, start=1):
        if row["passage_id"] not in corpus.items:
            raise DataError(f"Row {line}: passage {row['passage_id']!r} is not in the corpus. Labels must use the current passage IDs.")
        if queries.setdefault(row["query_id"], row["query"]) != row["query"]:
            raise DataError(f"Row {line}: query {row['query_id']!r} appears with two different texts.")
        labels.setdefault(row["query_id"], {})[row["passage_id"]] = number(row, "relevance", line, 0, 3)
    usable = [q for q in queries if any(r > 0 for r in labels[q].values())]
    if not usable:
        raise DataError("No query has a relevant passage.")

    everything = set(corpus.items)
    ranked: dict[str, dict[str, list[str]]] = {n: {} for n in ("BM25", "Dense (SBERT)", "RRF fusion", "RRF + cross-encoder")}
    for q in usable:
        sparse = corpus.bm25.search(queries[q], everything, cfg.candidates_per_retriever)
        dense = corpus.dense.search(queries[q], everything, cfg.candidates_per_retriever)
        fused = reciprocal_rank_fusion([sparse, dense], cfg.rrf_k)
        top = [d for d, _ in fused[:cfg.rerank_top]]
        logits = services.models.reranker.logits(queries[q], [f"{corpus.items[d].title}. {corpus.items[d].text}" for d in top])
        reranked = [d for d, _ in sorted(zip(top, logits), key=lambda p: (-p[1], p[0]))]
        for name, ids in zip(ranked, ([d for d, _ in sparse], [d for d, _ in dense], [d for d, _ in fused], reranked)):
            ranked[name][q] = ids

    samples = stats.cluster_samples(usable, args.bootstrap, results.seed)
    measures = [(f"Recall@{k}", lambda ids, rel, k=k: stats.recall_at(ids, rel, k)) for k in CUTOFFS]
    measures.append(("nDCG@10", lambda ids, rel: stats.ndcg_at(ids, rel, 10)))
    per_query = {name: {m: np.array([f(ranked[name][q], labels[q]) for q in usable]) for m, f in measures} for name in ranked}
    table, plot = [], []
    for name in ranked:
        low, high = stats.bootstrap_ci(np.mean, [per_query[name]["nDCG@10"]], samples)
        table.append([name, *(float(per_query[name][m].mean()) for m, _ in measures), low, high])
        plot.append({"label": name, "value": table[-1][-3], "low": low, "high": high})
    results.table("retrieval_metrics", f"Passage retrieval over {len(usable)} queries and {len(everything)} passages",
                  ["Stage", *(m for m, _ in measures), "nDCG CI low", "nDCG CI high"], table)
    results.plot("nDCG@10 (higher is better)", plot)
    if skipped := len(queries) - len(usable):
        results.notes.append(f"{skipped} queries without any relevant passage were left out.")
    if len(everything) < 100:
        results.notes.append(f"The corpus has only {len(everything)} passages, which makes retrieval easy. Recall will look better than in a realistic corpus.")
    results.write()


if __name__ == "__main__":
    main()
