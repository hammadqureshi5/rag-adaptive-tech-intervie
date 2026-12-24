"""5. Behaviour of the adaptive engine, from real session logs and in simulation.

    python -m eval.eval_adaptive [--logs ../logs] [--judgements judgements.csv] [--simulate 400]

Logs: how many answers a skill needs before its estimate is stable, and (with a file of columns
session_id, overall) the correlation of the fit score with the experts' overall judgement.

Simulation: candidates of KNOWN ability answer through the real selection, P_t, tier and stop code.
Only the answers are simulated, with a one-parameter logistic curve:
    expected score = 1 / (1 + exp(-SLOPE * (ability - difficulty[tier])))  plus noise.
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np

from app.adaptive.engine import next_tier, update_proficiency
from app.adaptive.selector import select_next
from app.adaptive.stop_rule import is_stable, stop_reason
from app.core.logging import read_events
from app.core.settings import ROOT, Settings
from app.models.schemas import (AnswerRecord, InterviewQuestion, KeyPoint, MatchedSkill, ScoreResult, SkillState)
from app.report.fit_score import evidence_only, fit_score
from app.skills.planner import build_plan
from eval import stats
from eval.common import DataError, arguments, number, read_csv, start

SLOPE = 5.0
DIFFICULTY = {1: 0.25, 2: 0.50, 3: 0.75}
NOISE = 0.10
ARMS = {"adaptive": "Adaptive (system)", "random_order": "Random skill order, adaptive tier",
        "random_all": "Random skill order, random tier"}


# ---- Session logs ----
def answers_until_stable(path: list[tuple[float, float]], epsilon: float) -> int | None:
    """First answer count n >= 2 at which the last two changes in P were both below epsilon."""
    for n in range(2, len(path) + 1):
        if all(abs(after - before) < epsilon for before, after in path[n - 2:n]):
            return n
    return None


def from_logs(folder: Path, judgements: Path | None, settings: Settings, results) -> None:
    sessions, paths = {}, []
    for file in sorted(folder.glob("*.jsonl")):
        events = read_events(file)
        reports = [e["data"]["report"] for e in events if e["event"] == "report"]
        if not reports or events[0]["session_id"].startswith("demo-"):
            continue
        sessions[events[0]["session_id"]] = reports[-1]["fit_score"]
        by_skill: dict[str, list] = {}
        for e in events:
            if e["event"] == "answer_scored":
                by_skill.setdefault(e["data"]["skill"], []).append((e["data"]["p_before"], e["data"]["p_after"]))
        paths += by_skill.values()
    if not sessions:
        results.notes.append(f"No completed interviews were found in {folder}, so only the simulation was run.")
        return
    stable = [answers_until_stable(p, settings.adaptive.epsilon) for p in paths]
    reached = [n for n in stable if n]
    results.table("adaptive_stability", "Answers until a skill's estimate is stable, from session logs",
                  ["Interviews", "Skill estimates", "Became stable", "% stable", "Median answers", "Mean answers per skill"],
                  [[len(sessions), len(paths), len(reached), 100 * len(reached) / len(paths),
                    float(np.median(reached)) if reached else None, float(np.mean([len(p) for p in paths]))]],
                  f"Stable: both of the last two changes in P are below {settings.adaptive.epsilon:g}.")
    if judgements:
        rows = read_csv(judgements, ["session_id", "overall"])
        pairs = [(sessions[r["session_id"]], number(r, "overall", i, -1e9, 1e9)) for i, r in enumerate(rows, start=1)
                 if sessions.get(r["session_id"]) is not None]
        if len(pairs) < 3:
            raise DataError("Fewer than three judged sessions match a completed interview.")
        fit, overall = map(np.array, zip(*pairs))
        samples = stats.cluster_samples(range(len(pairs)), 2000, results.seed)
        results.table("adaptive_validity", "Fit score against experts' overall judgement", ["Measure", "Value", "CI low", "CI high", "n"],
                      [[n, f(fit, overall), *stats.bootstrap_ci(f, [fit, overall], samples), len(pairs)]
                       for n, f in (("Pearson r", stats.pearson), ("Spearman rho", stats.spearman))])


# ---- Simulation ----
def expected_score(ability: float, tier: int) -> float:
    return 1 / (1 + np.exp(-SLOPE * (ability - DIFFICULTY[tier])))


def simulate(plan_skills: list[MatchedSkill], seniority: str, ability: dict[str, float], arm: str, settings: Settings,
             seed: int, limit: int = 10**9) -> list[SkillState]:
    """`limit` cuts the interview short. Answer noise depends only on (seed, skill, answer number), so all arms face the same candidate."""
    cfg = settings.adaptive
    order = random.Random(f"{seed}-order")
    plan = build_plan(plan_skills, seniority, settings.planner)
    states = [SkillState(plan=p, p=p.p0, tier=p.start_tier, budget=p.budget) for p in plan.skills]
    while (sum(len(s.answers) for s in states) < limit and
           not stop_reason(states, 0.0, cfg.epsilon, cfg.min_answers_required_skill, cfg.session_time_limit_s)):
        if arm == "adaptive":
            state = select_next(states, cfg.tau_high, cfg.unconfirmed_claim_bonus)
        else:
            state = order.choice([s for s in states if s.remaining > 0])
        if arm == "random_all":
            state.tier = order.randint(1, 3)
        noise = random.Random(f"{seed}-{state.plan.key}-{len(state.answers)}").gauss(0, NOISE)
        score = float(np.clip(expected_score(ability[state.plan.key], state.tier) + noise, 0, 1))
        p = update_proficiency(state.p, score, cfg.alpha)
        tier = next_tier(p, state.tier, cfg.tau_high, cfg.tau_low)
        question = InterviewQuestion(id="s", text="s", skill=state.plan.key, tier=state.tier, bloom_level="apply", source="bank",
                                     reference_answers=["s"], key_points=[KeyPoint(text="s")])
        state.answers.append(AnswerRecord(question=question, answer="", p_before=state.p, p_after=p, tier_before=state.tier,
                                          result=ScoreResult(raw=score, score=score, calibrated=True, key_points=[]),
                                          tier_after=tier, elapsed_s=0, late=False))
        state.p, state.tier = p, tier
    return states


def candidate(rng: random.Random, inflated: float = 0.0) -> tuple[list[MatchedSkill], dict[str, float]]:
    """Five required and two preferred skills. CV claims follow ability with some error, except that
    a share `inflated` of candidates lists every skill as advanced."""
    level = rng.betavariate(2.5, 2.5)
    inflates = rng.random() < inflated
    skills, ability = [], {}
    for i in range(7):
        true = min(1.0, max(0.0, rng.gauss(level, 0.15)))
        claimed = min(1.0, max(0.0, rng.gauss(true, 0.2)))
        matched = rng.random() < 0.7 or inflates
        claimed = 1.0 if inflates else claimed
        ability[f"s{i}"] = true
        skills.append(MatchedSkill(
            key=f"s{i}", display=f"s{i}", known=True, status="matched" if matched else "missing",
            requirement="required" if i < 5 else "preferred", weight=1.0 if i < 5 else 0.5,
            claimed_level=("beginner" if claimed < 0.4 else "intermediate" if claimed < 0.7 else "advanced") if matched else None))
    return skills, ability


def _fits(states: list[SkillState], alpha: float) -> tuple[float, float]:
    """(evidence-only fit, fit using P_t) over the skills that were asked about."""
    asked = [s for s in states if s.answers]
    return (fit_score([(s.plan.weight, evidence_only(s.p, s.plan.p0, len(s.answers), alpha)) for s in asked]),
            fit_score([(s.plan.weight, s.p) for s in asked]))


def _true_fit(skills: list[MatchedSkill], ability: dict[str, float]) -> float:
    return fit_score([(s.weight, ability[s.key]) for s in skills])


def run_simulation(n: int, seniority: str, settings: Settings, results, bootstrap: int) -> None:
    rng = random.Random(results.seed)
    people = [candidate(rng) for _ in range(n)]
    alpha = settings.adaptive.alpha
    rows, plot, tiers = [], [], []
    samples = stats.cluster_samples(range(n), bootstrap, results.seed)
    for arm, label in ARMS.items():
        true_fit, fits, fits_p, asked, stable, start1, promoted = [], [], [], [], [], 0, 0
        for i, (skills, ability) in enumerate(people):
            states = [s for s in simulate(skills, seniority, ability, arm, settings, results.seed * 100003 + i) if s.answers]
            true_fit.append(_true_fit(skills, ability))
            by_evidence, by_p = _fits(states, alpha)
            fits.append(by_evidence)
            fits_p.append(by_p)
            asked.append(sum(len(s.answers) for s in states))
            stable += [is_stable(s, settings.adaptive.epsilon, 2) for s in states]
            if arm == "adaptive":
                low = [s for s in states if s.plan.start_tier == 1]
                start1 += len(low)
                promoted += sum(any(a.tier_after > 1 for a in s.answers) for s in low)
        truth, fit, with_p = map(np.array, (true_fit, fits, fits_p))
        rho, (low_ci, high_ci) = stats.spearman(truth, fit), stats.bootstrap_ci(stats.spearman, [truth, fit], samples)
        rows.append([label, rho, low_ci, high_ci, stats.spearman(truth, with_p), float(np.mean(asked)), 100 * float(np.mean(stable))])
        plot.append({"label": label, "value": rho, "low": low_ci, "high": high_ci})
        if arm == "adaptive":
            tiers = [[seniority, settings.planner.budgets[seniority], start1, 100 * promoted / start1 if start1 else None]]
    results.table("adaptive_simulation", f"Simulation with {n} candidates of known ability ({seniority} level)",
                  ["Question order", "Rank corr. with true fit", "CI low", "CI high", "Same, using P_t", "Mean questions", "% skills stable"], rows,
                  "Rank correlation between each candidate's fit score and their true weighted ability.")
    results.table("adaptive_tier1", "How often a skill that starts at tier 1 is ever promoted (simulation)",
                  ["Level", "Budget", "Skills starting at tier 1", "% promoted"], tiers)
    results.plot("Rank correlation with true ability (higher is better)", plot)

    budget = settings.planner.budgets[seniority]
    truth = np.array([_true_fit(*p) for p in people])
    steps = sorted({k for k in (3, 5, 7, budget) if k <= budget})
    results.table(
        "adaptive_short", "Rank correlation with true fit if the interview ends after k questions (simulation)",
        ["Question order", *(f"k = {k}" for k in steps)],
        [[label, *(stats.spearman(truth, np.array([_fits(simulate(*(p[0], seniority, p[1]), arm, settings, results.seed * 100003 + i, k), alpha)[0]
                                                  for i, p in enumerate(people)])) for k in steps)] for arm, label in ARMS.items()],
        "Each skill has a fixed number of questions, so once the whole budget is used the ORDER of skills cannot change any result.")

    claims = []
    for label, share in (("Honest claims", 0.0), ("30% of candidates claim everything", 0.3)):
        group_rng = random.Random(results.seed)
        group = [candidate(group_rng, share) for _ in range(n)]
        true = np.array([_true_fit(*p) for p in group])
        pairs = np.array([_fits(simulate(s, seniority, a, "adaptive", settings, results.seed * 100003 + i), alpha) for i, (s, a) in enumerate(group)])
        claims.append([label, stats.spearman(true, pairs[:, 0]), stats.spearman(true, pairs[:, 1])])
    # The same people with the same ability and answer noise; only what their CV claims is changed.
    bias = []
    for level in ("beginner", "intermediate", "advanced"):
        changed = [([k.model_copy(update={"claimed_level": level}) if k.status == "matched" else k for k in s], a) for s, a in people]
        pairs = np.array([_fits(simulate(s, seniority, a, "adaptive", settings, results.seed * 100003 + i), alpha) for i, (s, a) in enumerate(changed)])
        bias.append([f"Everyone claims {level}", float(pairs[:, 0].mean()), float(pairs[:, 1].mean())])
    results.table("adaptive_claim_bias", f"Mean fit score when only the CV claim changes ({seniority} level, simulation)",
                  ["Claim", "Answers only", "Using P_t (includes the claim)"], bias,
                  f"True mean fit is {truth.mean():.1f} in every row. A fair score would not change between rows.")
    results.table("adaptive_claims", "Effect of CV claims on the two fit scores (simulation)",
                  ["Candidates", "Answers only", "Using P_t (includes the claim)"], claims, "Rank correlation with true fit.")
    results.notes.append("The simulation depends on its answer model (logistic curve, noise 0.10). It shows how the rules behave, not how real candidates behave.")
    results.meta["simulation"] = {"slope": SLOPE, "difficulty": DIFFICULTY, "noise": NOISE, "n": n}


def main(argv: list[str] | None = None) -> None:
    parser = arguments(__doc__.split("\n")[0])
    parser.add_argument("--logs", type=Path, default=None, help="default: the logs folder in settings.yaml")
    parser.add_argument("--judgements", type=Path, default=None)
    parser.add_argument("--simulate", type=int, default=400, help="number of simulated candidates; 0 = none")
    parser.add_argument("--seniority", choices=["intern", "junior", "mid", "senior", "lead"], default="mid")
    args = parser.parse_args(argv)
    settings, results = start("adaptive", args)
    from_logs(args.logs or settings.resolve(settings.paths.logs), args.judgements, settings, results)
    if args.simulate:
        run_simulation(args.simulate, args.seniority, settings, results, args.bootstrap)
    results.write()


if __name__ == "__main__":
    main()
