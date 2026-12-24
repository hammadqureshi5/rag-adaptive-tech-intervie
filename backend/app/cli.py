"""Command-line demo: a full SIMULATED interview for each synthetic candidate.

    python -m app.cli demo [--candidate a|b|c|all] [--no-models] [--mode hybrid]

Simulated answers are built from the reference answers, so the scores show that the
pipeline works. They say nothing about how well scoring agrees with human experts.
"""
from __future__ import annotations

import argparse
import random
import sys

import yaml

from app.core.logging import EventLog
from app.core.settings import ROOT, load_settings
from app.models.schemas import InterviewQuestion
from app.pipeline import InterviewSession, Services
from app.scoring.keypoint_scorer import split_units

DEMOS = {  # candidate -> (CV, JD, simulated ability 0-1)
    "a": ("candidate_a_junior_backend.docx", "junior_backend", 0.65),
    "b": ("candidate_b_mid_frontend.pdf", "mid_frontend", 0.85),
    "c": ("candidate_c_senior_data.docx", "senior_data_engineer", 1.0),
}


class SimulatedClock:
    """Lets the demo exercise time limits without waiting."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def simulated_answer(question: InterviewQuestion, ability: float, rng: random.Random) -> str:
    """Include each reference sentence with a chance that falls as the tier rises."""
    chance = max(0.05, ability - 0.15 * (question.tier - 1))
    known = [s for s in split_units(question.reference_answers[0]) if rng.random() < chance]
    return " ".join(known) or "I am not sure about this one."


def run_demo(services: Services, name: str, out=print):
    cv_file, jd_name, ability = DEMOS[name]
    data = ROOT / "data"
    jd = yaml.safe_load((data / "sample_jds" / f"{jd_name}.yaml").read_text("utf-8"))
    rng = random.Random(f"{services.settings.seed}-{name}")
    clock = SimulatedClock()
    log = EventLog(f"demo-{name}", services.settings.resolve(services.settings.paths.logs) / f"demo-{name}.jsonl",
                   clock=clock)
    session = InterviewSession(services, f"demo-{name}", log, clock)

    out(f"\n{'=' * 78}\nSYNTHETIC CANDIDATE {name.upper()}  ->  {jd['title']}\n{'=' * 78}")
    cv = services.ingest_cv((data / "synthetic_cvs" / cv_file).read_bytes(), cv_file)
    out(f"Redacted: {cv.counts}")
    out("CV as sent to the LLM (first lines):")
    for line in [l for l in cv.text.splitlines() if l][:7]:
        out(f"   {line}")

    plan = session.prepare(cv, jd["title"], jd["description"])
    out(f"\nPlan: seniority={plan.seniority}, budget={plan.total_budget}")
    out(f"   {'skill':<18}{'status':<10}{'need':<11}{'claim':<14}{'tier':<6}{'P0':<6}questions")
    for s in plan.skills:
        out(f"   {s.display:<18}{s.status:<10}{s.requirement:<11}{s.claimed_level or '-':<14}"
            f"{s.start_tier:<6}{s.p0:<6}{s.budget}")

    out(f"\nInterview (simulated ability {ability}):")
    while question := session.next_question():
        answer = simulated_answer(question, ability, rng)
        clock.now += rng.uniform(60, 150)
        r = session.submit_answer(answer)
        covered = sum(k.covered for k in r.result.key_points)
        out(f" {len(session.asked):>2}. [{question.source}] {question.skill} tier {question.tier}: {question.text[:84]}")
        out(f"     score {r.result.score:.2f}  key points {covered}/{len(r.result.key_points)}  "
            f"P {r.p_before:.3f} -> {r.p_after:.3f}  tier {r.tier_before} -> {r.tier_after}")

    report = session.report()
    out(f"\nReport: stopped because {report.stop_reason}"
        + ("" if report.calibrated else "   [UNCALIBRATED: raw similarity, not an expert scale]"))
    out(f"   Job fit {report.fit_score:.1f}/100 ({report.fit_estimate})   answers only: {report.fit_score_evidence_only:.1f}   "
        f"JD weight assessed: {report.jd_weight_coverage:.0%}")
    out(f"   {'skill':<18}{'n':<4}{'mean':<7}{'evidence':<10}{'P_t':<7}{'claimed':<14}{'shown':<14}verdict")
    for s in report.skills:
        if s.questions:
            out(f"   {s.display:<18}{s.questions:<4}{s.mean_score:<7.2f}{s.evidence_estimate:<10.2f}{s.p_final:<7.2f}"
                f"{s.claimed_level or '-':<14}{s.demonstrated_level or '-':<14}{s.verdict}")
    out(f"   Feedback ({report.feedback_source}): {report.feedback.summary}")
    for item in report.feedback.items:
        out(f"   - {item.skill}: {item.feedback[:150]}")
    path = log.path.with_suffix(".report.json")
    path.write_text(report.model_dump_json(indent=2), "utf-8")
    out(f"   Log ({len(log.events)} events): {log.path}\n   Report: {path}")
    return session, report


def demo_link(api: str = "http://127.0.0.1:8000", site: str = "http://localhost:5173") -> None:
    import getpass
    import os
    import time

    import httpx

    password = os.environ.get("INTERVIEW_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    try:
        with httpx.Client(base_url=api, timeout=30) as http:
            login = http.post("/api/auth/login", json={"password": password})
            if login.status_code == 401:
                sys.exit("Wrong admin password.")
            http.headers["Authorization"] = f"Bearer {login.raise_for_status().json()['token']}"
            body = yaml.safe_load((ROOT / "data/sample_jds/junior_backend.yaml").read_text("utf-8"))
            job = http.post("/api/jobs", json=body).raise_for_status().json()
            while job["status"] == "processing":
                time.sleep(0.5)
                job = http.get(f"/api/jobs/{job['id']}").raise_for_status().json()
    except httpx.TransportError:
        sys.exit("The server is not running. Start it with: .\\run.ps1 dev")
    if job["status"] != "ready":
        sys.exit(job["error"])
    print(f"Interview link for '{job['title']}':\n  {site}/apply/{job['link_token']}")
    print(f"Sample CVs to upload are in {ROOT / 'data' / 'synthetic_cvs'}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="simulated interviews in the terminal")
    commands.add_parser("demo-link", help="create a sample job on the running server and print its interview link")
    demo.add_argument("--candidate", choices=[*DEMOS, "all"], default="all")
    demo.add_argument("--no-models", action="store_true", help="lexical stand-ins instead of SBERT")
    demo.add_argument("--mode", choices=["hybrid", "bank_only", "generate_only", "generate_no_retrieval"])
    args = parser.parse_args()
    if args.command == "demo-link":
        return demo_link()
    settings = load_settings()
    if args.mode:
        settings.generation.mode = args.mode
    services = Services.build(settings, use_models=not args.no_models)
    print(f"LLM: {settings.llm.provider}   mode: {settings.generation.mode}   "
          f"scoring: {'lexical stand-in' if args.no_models else settings.models.embedder}")
    for name in DEMOS if args.candidate == "all" else [args.candidate]:
        run_demo(services, name)


if __name__ == "__main__":
    main()
