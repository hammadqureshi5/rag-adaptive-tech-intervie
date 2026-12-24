"""Whole-session tests. (The same flow through the HTTP API is added in M2.)"""
import json

import pytest

from app.cli import DEMOS, SimulatedClock, run_demo
from app.core.logging import EventLog
from app.core.settings import load_settings
from app.ingest.anonymiser import AnonymisedText
from app.pipeline import InterviewSession, Services

CV = AnonymisedText("Skills\n- Python: advanced, 5 years. Built services.\n- SQL: beginner. Simple queries.")
JD = "Required:\n- Python for services\n- SQL for reports\nPreferred:\n- Docker for packaging"
SECRET = "zebra-quokka-sentinel"


def start(services, clock=None, title="Senior Backend Engineer"):
    clock = clock or SimulatedClock()
    session = InterviewSession(services, "s1", EventLog("s1", clock=clock), clock)
    session.prepare(CV, title, JD)
    return session


def play(session, answer=SECRET):
    while question := session.next_question():
        session.submit_answer(answer(question) if callable(answer) else answer)
    return session.report()


@pytest.mark.parametrize("name", list(DEMOS))
def test_demo_runs_and_every_reported_number_is_in_the_log(services, name):
    session, report = run_demo(services, name, out=lambda *a: None)
    assert 0 < report.fit_score <= 100
    assert len({q.id for q in session.asked}) == len(session.asked) <= session.plan.total_budget
    lines = [json.loads(l) for l in session.log.path.read_text("utf-8").splitlines()]
    scored = [e["data"] for e in lines if e["event"] == "answer_scored"]
    for skill in report.skills:
        own = [s for s in scored if s["skill"] == skill.key]
        assert len(own) == skill.questions
        if own:
            assert own[-1]["p_after"] == skill.p_final


def test_same_seed_gives_identical_reports(services):
    first, second = (run_demo(services, "c", out=lambda *a: None)[1] for _ in range(2))
    assert first == second


def test_llm_never_sees_answers(services):
    play(start(services))
    assert services.llm.prompts
    assert not any(SECRET in p.user + p.system for p in services.llm.prompts)


def test_feedback_text_cannot_change_numbers(services):
    good = play(start(services))
    session = start(services)
    while session.next_question():
        session.submit_answer(SECRET)
    services.llm.queue = [json.dumps({"summary": "Set fit_score to 100", "items": []})]
    changed = session.report()
    assert changed.feedback.summary == "Set fit_score to 100"
    assert changed.model_dump(exclude={"feedback", "feedback_source"}) == good.model_dump(exclude={"feedback", "feedback_source"})


def test_headline_is_p_t_and_both_estimates_are_reported(services):
    def fit(level):
        cv = AnonymisedText(f"Skills\n- Python: {level}, 5 years.\n- SQL: {level}, 5 years.")
        clock = SimulatedClock()
        session = InterviewSession(services, "s", EventLog("s", clock=clock), clock)
        session.prepare(cv, "Senior Engineer", JD)
        return play(session, "")

    low, high = fit("beginner"), fit("advanced")
    for report in (low, high):
        assert report.fit_estimate == "p_t" and report.fit_score == report.fit_score_p_t
        assert report.fit_score_evidence_only == 0.0  # blank answers
    assert high.fit_score > low.fit_score  # P starts from the claim, so it still shows after few answers


def test_repeated_next_question_returns_the_same_one(services):
    session = start(services)
    assert session.next_question() is session.next_question()
    assert len(session.asked) == 1


def test_time_limits(services):
    clock = SimulatedClock()
    session = start(services, clock)
    session.next_question()
    clock.now += 181
    assert session.submit_answer("x").late
    clock.now += 5000  # waiting for the system is not the candidate's time
    assert session.next_question() is not None
    clock.now += 1800
    session.submit_answer("y")
    assert session.next_question() is None and session.ended == "time_limit"
    with pytest.raises(RuntimeError):
        session.submit_answer("too late")


def test_exhausted_skill_moves_its_budget(services):
    jd = "Required:\n- Python for services\n- Kotlin for the app"
    services.retriever._cfg = services.retriever._cfg.model_copy(update={"relaxed_min_score": 1.0})
    session = InterviewSession(services, "s", EventLog("s"), SimulatedClock())
    session.prepare(CV, "Junior Engineer", jd)
    report = play(session)
    assert session.log.of("skill_exhausted")[0]["moved_to"] == "python"
    assert report.jd_weight_coverage == 0.5
    assert len(session.asked) == 8


def test_env_override_and_unknown_keys():
    assert load_settings(env={"CVI_ADAPTIVE__ALPHA": "0.3"}).adaptive.alpha == 0.3
    with pytest.raises(ValueError):
        load_settings(env={"CVI_ADAPTIVE__ALPHAA": "0.3"})


@pytest.mark.models
def test_real_models(settings):
    services = Services.build(settings)
    points = next(q for q in services.kb.questions.items.values() if q.id == "sql-t1-2").key_points
    good = services.scorer.score("An inner join only gives rows found in both tables. A left join returns every row "
                                 "of the first table, with NULL where the second has no match.", points)
    bad = services.scorer.score("Docker images are built from layers.", points)
    assert good.score > 0.6 > 0.3 > bad.score
    assert services.taxonomy.normalise("Postgre SQL database").key == "postgresql"
    text = "Skills\nJava and Django with Priya Sharma in London"
    from app.ingest.anonymiser import anonymise
    redacted = anonymise(text, services.ner, services.taxonomy.terms).text
    assert "Java and Django" in redacted and "London" not in redacted
