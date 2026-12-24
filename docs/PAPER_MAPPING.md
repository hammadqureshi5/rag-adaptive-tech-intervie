# From the paper to the code

A test checks that every function named here exists. Default values are in `config/settings.yaml`.

## Scoring

| Paper | Formula | Code |
|---|---|---|
| Answer units | sentences; each fenced code block is one unit | `backend/app/scoring/keypoint_scorer.py::split_units` |
| Key-point similarity | sim_i = max over units u of cos(SBERT(u), SBERT(k_i)), floored at 0 | `backend/app/scoring/keypoint_scorer.py::KeyPointScorer.score` |
| Raw score | Σ w_i · sim_i / Σ w_i | `backend/app/scoring/keypoint_scorer.py::weighted_score` |
| Calibration | isotonic or linear fit on training participants, clipped to [0, 1] | `backend/app/scoring/calibration.py::Calibrator` |

An empty answer scores 0 whatever the calibration says.

## Adaptation

| Paper | Formula | Code |
|---|---|---|
| Proficiency | P_t = (1 − α) · P_{t−1} + α · S_t, α = 0.4 | `backend/app/adaptive/engine.py::update_proficiency` |
| Tier | up if P_t ≥ 0.70, down if P_t ≤ 0.35; both limits inclusive, tiers 1 to 3 | `backend/app/adaptive/engine.py::next_tier` |
| Skill priority | weight · (1 / (1 + n) + 0.25 if the CV claim is not yet confirmed) | `backend/app/adaptive/selector.py::priority` |
| Next skill | highest priority with questions left; ties follow job order | `backend/app/adaptive/selector.py::select_next` |
| Stable skill | at least 2 answers and \|ΔP\| < 0.05 for each of the last two | `backend/app/adaptive/stop_rule.py::is_stable` |
| Stop rule | budget used, or every required skill stable, or time limit | `backend/app/adaptive/stop_rule.py::stop_reason` |

P is rounded to 10 decimals so that floating-point noise cannot flip the inclusive limits.

## Planning

| Paper | Rule | Code |
|---|---|---|
| Skill normalisation | alias, then embedding similarity ≥ 0.80, else unknown | `backend/app/skills/taxonomy.py::Taxonomy.normalise` |
| Matching | matched, missing, CV only; weights 1.0 and 0.5 | `backend/app/skills/matching.py::match_skills` |
| Budget | one question per required skill, the rest in proportion to weight | `backend/app/skills/planner.py::allocate_budget` |
| Starting tier | missing → 1; otherwise the claim, capped by seniority | `backend/app/skills/planner.py::starting_tier` |
| Seniority | a rule on the job title overrides the LLM | `backend/app/ingest/jd_extract.py::seniority_from_title` |

## Retrieval and generation

| Paper | Formula | Code |
|---|---|---|
| Rank fusion | RRF(d) = Σ 1 / (60 + rank(d)) over BM25 and dense | `backend/app/retrieval/fusion.py::reciprocal_rank_fusion` |
| Re-ranker score | sigmoid of the cross-encoder logit | `backend/app/retrieval/rerank.py::normalise_logit` |
| Query for bank questions | job context + skill, **no CV evidence** | `backend/app/retrieval/retriever.py::bank_query` |
| Query for passages | job context + CV evidence + skill | `backend/app/retrieval/retriever.py::passage_query` |
| Retrieve or generate | bank question if its score ≥ θ, otherwise generate | `backend/app/generation/question_gen.py::QuestionService.next_question` |
| JSON repair | one local clean-up, no second request | `backend/app/llm/base.py::parse_json_output` |

## Report

| Paper | Formula | Code |
|---|---|---|
| Job fit | 100 · Σ w_s · P_s / Σ w_s over the skills that were asked about | `backend/app/report/fit_score.py::fit_score` |
| Answers-only estimate | (P_n − (1 − α)^n · P0) / (1 − (1 − α)^n) | `backend/app/report/fit_score.py::evidence_only` |
| Shown level | score band, no higher than the hardest tier asked | `backend/app/report/fit_score.py::demonstrated_tier` |
| Verdict | claimed level compared with shown level, from 2 answers | `backend/app/report/fit_score.py::verdict` |

## Evaluation

| Paper | Notes | Code |
|---|---|---|
| Three classes | weak ≤ 0.35 < partial < 0.70 ≤ strong | `backend/eval/stats.py::to_class` |
| 95% intervals | bootstrap that resamples participants | `backend/eval/stats.py::cluster_samples` |
| Error comparison | paired Wilcoxon on absolute errors | `backend/eval/stats.py::wilcoxon_abs_errors` |
| Correlation comparison | Williams' t, n − 3 degrees of freedom | `backend/eval/stats.py::williams_test` |
| Macro-F1 comparison | paired bootstrap | `backend/eval/stats.py::paired_bootstrap_p` |
| Multiple tests | Holm–Bonferroni | `backend/eval/stats.py::holm` |
| nDCG | gain 2^rel − 1, discount log2(rank + 1) | `backend/eval/stats.py::ndcg_at` |
| Difficulty match | quadratic-weighted kappa | `backend/eval/stats.py::weighted_kappa` |
| Simulated answers | logistic in ability minus tier difficulty, plus noise | `backend/eval/eval_adaptive.py::expected_score` |

## Findings that affect how results can be described

These come from the simulation in `eval_adaptive.py` with the default settings. They depend on its answer model and should be
checked with real interviews.

1. **P and the CV claim.** P starts from the claimed level, and after one answer 60% of it is still P0. The answers-only
   estimate removes P0 but does not allow for difficulty. For the same simulated senior candidates it averaged 71 if all
   claimed "beginner" and 40 if all claimed "advanced", against 53 and 48 with P and a true mean of 49. P is therefore the
   headline. Neither is free of the claim.
2. **Skill order.** Each skill has a fixed number of questions, so once the full budget is used the order of skills cannot
   change any score. An adaptive-versus-random-order comparison is only meaningful for interviews that end early.
3. **Promotion from tier 1** happened for about 2% of skills, because P has to climb from 0.25 to 0.70 in one to four answers.
4. **The stability rule** was met by about 6% of skills within the budget, so most interviews end when the budget is used.
5. **θ = 0.5** is not calibrated. In the three demo interviews, 1 of 30 questions came from the bank.
