"""The full product flow through HTTP, with MockLLM and lexical stand-in models."""
import json
import shutil
import time

import pytest
import yaml
from fastapi.testclient import TestClient

from app import workflow
from app.core.runtime import Runtime
from app.core.settings import ROOT
from app.llm.base import LLMCallError
from app.main import create_app

JD = yaml.safe_load((ROOT / "data/sample_jds/junior_backend.yaml").read_text("utf-8"))
CV = ROOT / "data/synthetic_cvs/candidate_a_junior_backend.docx"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A private copy of everything the API can modify."""
    monkeypatch.setenv("INTERVIEW_ADMIN_PASSWORD", "test-password")
    monkeypatch.delenv("INTERVIEW_CV_KEY", raising=False)
    for name in ("taxonomy.yaml", "question_bank.csv"):
        shutil.copy(ROOT / "data" / name, tmp_path / name)
    shutil.copytree(ROOT / "data/passages", tmp_path / "passages")
    raw = yaml.safe_load((ROOT / "config/settings.yaml").read_text("utf-8"))
    raw["llm"]["provider"] = "mock"
    raw["paths"] = {k: str(tmp_path / v) for k, v in {
        "taxonomy": "taxonomy.yaml", "question_bank": "question_bank.csv", "passages": "passages",
        "logs": "logs", "database": "app.db", "raw_cvs": "raw"}.items()}
    raw["scoring"]["calibration_file"] = str(tmp_path / "calibration.json")
    (tmp_path / "settings.yaml").write_text("# keep this comment\n" + yaml.safe_dump(raw, sort_keys=False), "utf-8")
    return tmp_path


@pytest.fixture
def client(project):
    with TestClient(create_app(lambda: Runtime(project / "settings.yaml", use_models=False))) as c:
        token = c.post("/api/auth/login", json={"password": "test-password"}).json()["token"]
        c.admin = {"Authorization": f"Bearer {token}"}
        c.rt = c.app.state.runtime
        yield c


def make_job(client):
    job = client.post("/api/jobs", json=JD, headers=client.admin)
    assert job.status_code == 202
    return client.get(f"/api/jobs/{job.json()['id']}", headers=client.admin).json()


def upload(client, job, **form):
    return client.post(f"/api/apply/{job['link_token']}", files={"cv": ("Real Name CV.docx", CV.read_bytes())},
                       data={"consent": "true", **form})


def begin(client, job=None):
    token = upload(client, job or make_job(client)).json()["token"]
    assert client.post(f"/api/interview/{token}/confirm", json={}).status_code == 202
    assert client.post(f"/api/interview/{token}/start").status_code == 202
    return token


def state(client, token):
    return client.get(f"/api/interview/{token}").json()


def finish(client, token, answer="Python uses objects. SQL joins return matching rows."):
    while (s := state(client, token))["status"] == "interviewing":
        client.post(f"/api/interview/{token}/answer", json={"question_id": s["question"]["id"], "text": answer})
    return s


def only_interview(client, job):
    rows = client.get(f"/api/jobs/{job['id']}/interviews", headers=client.admin).json()
    return client.get(f"/api/interviews/{rows[0]['id']}", headers=client.admin).json()


def test_full_flow_and_replay(client):
    job = make_job(client)
    assert job["status"] == "ready" and job["profile"]["seniority"] == "junior"
    welcome = client.get(f"/api/apply/{job['link_token']}").json()
    assert welcome["open"] and welcome["max_questions"] == 8

    token = upload(client, job).json()["token"]
    review = state(client, token)
    assert review["status"] == "review" and "[EMAIL]" in review["redacted_cv"]
    assert client.rt.current.llm.prompts and not any(p.task == "cv_extraction" for p in client.rt.current.llm.prompts)

    client.post(f"/api/interview/{token}/confirm", json={"hide": ["INVENTORY"]})
    assert state(client, token)["status"] == "ready"
    client.post(f"/api/interview/{token}/start")
    first = state(client, token)["question"]
    assert set(first) == {"id", "number", "total", "text", "time_limit_s", "remaining_s", "draft", "skill"}
    assert (first["number"], first["total"]) == (1, 8)

    done = finish(client, token)
    assert done["status"] == "completed" and "fit_score" not in done and "feedback" not in done
    detail = only_interview(client, job)
    assert detail["answered"] == 8 and [t["number"] for t in detail["transcript"]] == list(range(1, 9))
    assert detail["fit_score"] == detail["report"]["fit_score"]
    log = client.get(f"/api/interviews/{detail['id']}/log", headers=client.admin).text
    assert "inventory" not in log.lower() and "Real Name" not in log and "example.com" not in log

    result = client.post(f"/api/interviews/{detail['id']}/replay", headers=client.admin).json()
    assert result["matches"], result["differences"]
    assert result["events_original"] == result["events_replayed"] == len(log.splitlines())


def test_replay_detects_tampering_and_survives_knowledge_edits(client):
    job = make_job(client)
    finish(client, begin(client, job))
    session_id = only_interview(client, job)["id"]
    for q in client.get("/api/admin/questions?skill=python", headers=client.admin).json():
        client.delete(f"/api/admin/questions/{q['id']}", headers=client.admin)
    client.patch("/api/admin/settings", json={"adaptive": {"alpha": 0.2}}, headers=client.admin)
    replay = lambda: client.post(f"/api/interviews/{session_id}/replay", headers=client.admin).json()
    assert replay()["matches"]

    path = client.rt.log_path(session_id)
    events = [json.loads(l) for l in path.read_text("utf-8").splitlines()]
    scored = next(e for e in events if e["event"] == "answer_scored")
    scored["data"]["result"]["score"] += 0.01
    path.write_text("\n".join(map(json.dumps, events)), "utf-8")
    tampered = replay()
    assert not tampered["matches"] and "score" in tampered["differences"][0]


def test_exports(client):
    import csv
    import io

    import pymupdf

    job = make_job(client)
    token = begin(client, job)
    session_id = only_interview(client, job)["id"]
    export = lambda kind: client.get(f"/api/interviews/{session_id}/export?kind={kind}", headers=client.admin)
    assert export("pdf").status_code == 409
    finish(client, token, "=HYPERLINK(1) <b>markup</b> & caf\u00e9\nsecond line")
    detail = only_interview(client, job)

    pdf = export("pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    text = "".join(page.get_text() for page in pymupdf.open(stream=pdf.content))
    assert "Junior Backend Developer" in text and "<b>markup</b> & caf\u00e9" in text and "uncalibrated" in text
    assert f"Job fit: {detail['fit_score']:.0f} / 100" in text

    rows = list(csv.DictReader(io.StringIO(export("answers").content.decode("utf-8-sig"))))
    assert len(rows) == 8 and rows[0]["answer"].startswith("'=HYPERLINK")
    assert float(rows[0]["score"]) == pytest.approx(detail["transcript"][0]["result"]["score"], abs=1e-4)
    skills = list(csv.DictReader(io.StringIO(export("skills").content.decode("utf-8-sig"))))
    assert [s["skill"] for s in skills] == [s["display"] for s in detail["report"]["skills"]]


def test_ending_early_is_replayable(client):
    job = make_job(client)
    token = begin(client, job)
    question = state(client, token)["question"]
    client.post(f"/api/interview/{token}/answer", json={"question_id": question["id"], "text": "x"})
    state(client, token)
    client.post(f"/api/interview/{token}/end")
    assert state(client, token)["status"] == "completed"
    detail = only_interview(client, job)
    assert detail["report"]["stop_reason"] == "ended_by_candidate" and detail["answered"] == 1
    result = client.post(f"/api/interviews/{detail['id']}/replay", headers=client.admin).json()
    assert result["matches"], result["differences"]


def test_restart_keeps_question_draft_and_timer(client, project):
    job = make_job(client)
    token = begin(client, job)
    question = state(client, token)["question"]
    assert client.put(f"/api/interview/{token}/draft", json={"question_id": question["id"], "text": "half"}).status_code == 204
    time.sleep(0.05)
    with TestClient(create_app(lambda: Runtime(project / "settings.yaml", use_models=False))) as restarted:
        after = state(restarted, token)["question"]
        assert after["id"] == question["id"] and after["draft"] == "half"
        assert after["remaining_s"] < question["remaining_s"]
        assert finish(restarted, token)["status"] == "completed"


def test_recovery_of_an_interrupted_step(client):
    job = make_job(client)
    token = begin(client, job)
    row = workflow.load(client.rt, client.get(f"/api/jobs/{job['id']}/interviews", headers=client.admin).json()[0]["id"])
    question = state(client, token)["question"]
    session = workflow.open_session(client.rt, workflow.load(client.rt, row.id))
    session.submit_answer("answer")
    workflow.save(client.rt, session)
    session.log.emit("half_finished_step")  # the server dies here, before the next question
    workflow.recover(client.rt)
    assert state(client, token)["question"]["id"] != question["id"]
    finish(client, token)
    result = client.post(f"/api/interviews/{row.id}/replay", headers=client.admin).json()
    assert result["matches"], result["differences"]


def test_unusual_characters_do_not_break_the_log(client):
    job = make_job(client)
    finish(client, begin(client, job), "line\u2028separator \x85 \x0b \"quote\" \U0001f600 | ```a\nb```")
    session_id = only_interview(client, job)["id"]
    result = client.post(f"/api/interviews/{session_id}/replay", headers=client.admin).json()
    assert result["matches"], result["differences"]


def test_repeated_advance_keeps_the_draft(client):
    job = make_job(client)
    token = begin(client, job)
    question = state(client, token)["question"]
    client.put(f"/api/interview/{token}/draft", json={"question_id": question["id"], "text": "half"})
    workflow.advance(client.rt, only_interview(client, job)["id"])
    assert state(client, token)["question"]["draft"] == "half"


def test_survey_is_stored_once_and_separately(client):
    job = make_job(client)
    token = begin(client, job)
    send = lambda ratings: client.post(f"/api/interview/{token}/survey", json={"ratings": ratings, "comment": " ok "}).status_code
    assert send({"fairness": 4}) == 409  # not finished yet
    assert finish(client, token)["survey"] == "open"
    assert [send({"fairness": 6}), send({"other": 3}), send({})] == [422, 422, 422]
    assert send({"fairness": 4, "clarity": 5}) == 201
    assert send({"fairness": 1}) == 409
    assert state(client, token)["survey"] == "done"
    [stored] = client.get("/api/admin/surveys", headers=client.admin).json()
    assert stored["ratings"] == {"fairness": 4, "clarity": 5} and stored["comment"] == "ok"
    detail = only_interview(client, job)
    assert "survey" not in detail
    client.delete(f"/api/interviews/{detail['id']}", headers=client.admin)
    assert client.get("/api/admin/surveys", headers=client.admin).json() == []


def test_double_submit_is_rejected(client):
    token = begin(client)
    body = {"question_id": state(client, token)["question"]["id"], "text": "x"}
    assert client.post(f"/api/interview/{token}/answer", json=body).status_code == 202
    assert client.post(f"/api/interview/{token}/answer", json=body).status_code == 409
    assert client.put(f"/api/interview/{token}/draft", json=body).status_code == 409


def test_upload_validation(client):
    job = make_job(client)
    url = f"/api/apply/{job['link_token']}"
    send = lambda name, data, consent="true": client.post(url, files={"cv": (name, data)}, data={"consent": consent}).status_code
    assert send("cv.docx", CV.read_bytes(), "false") == 422
    assert send("cv.exe", b"MZ") == 415
    assert send("cv.pdf", b"not a pdf") == 415
    assert send("cv.docx", b"not a zip") == 415
    assert send("cv.pdf", b"%PDF-" + b"0" * 6 * 1024 * 1024) == 413
    assert client.get("/api/apply/wrong").status_code == 404
    token = client.post(url, files={"cv": ("cv.pdf", b"%PDF-1.4 broken")}, data={"consent": "true"}).json()["token"]
    assert state(client, token)["status"] == "failed" and state(client, token)["error"]


def test_llm_outage_can_be_retried(client, monkeypatch):
    token = upload(client, make_job(client)).json()["token"]

    def down(*_):
        raise LLMCallError("secret internal detail")

    with monkeypatch.context() as patch:
        patch.setattr("app.llm.mock.MockLLM._complete", down)
        client.post(f"/api/interview/{token}/confirm", json={})
    failed = state(client, token)
    assert failed["status"] == "review" and "secret" not in failed["error"]
    client.post(f"/api/interview/{token}/confirm", json={})
    assert state(client, token)["status"] == "ready"


def test_settings_variable_redirects_every_file(project, monkeypatch):
    """Without this, tests and second studies would silently edit the main project's data."""
    monkeypatch.setenv("INTERVIEW_SETTINGS", str(project / "settings.yaml"))
    rt = Runtime(use_models=False)
    assert rt.settings_path == project / "settings.yaml"
    assert all(project in p.parents for p in (rt.files.bank, rt.files.taxonomy, rt.files.passages, rt.logs))
    rt.engine.dispose()


def test_admin_routes_need_a_login(client):
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    public = ("/api/apply/", "/api/interview/", "/api/auth/", "/api/health")
    checked = 0
    for path, methods in client.app.openapi()["paths"].items():
        if path.startswith(public):
            continue
        for method in methods:
            url = path.replace("{", "").replace("}", "")
            assert client.request(method, url).status_code == 401, (method, path)
            checked += 1
    assert checked >= 25


def test_job_skills_can_be_corrected(client):
    job = make_job(client)
    url = f"/api/jobs/{job['id']}"
    edited = client.patch(url, json={"required_skills": [{"name": "Rust"}], "seniority": "senior"}, headers=client.admin).json()
    assert [s["name"] for s in edited["profile"]["required_skills"]] == ["Rust"]
    assert client.patch(url, json={"required_skills": [], "preferred_skills": []}, headers=client.admin).status_code == 422
    assert client.get(f"/api/apply/{job['link_token']}").json()["max_questions"] == 12


def test_delete_erases_the_candidate(client):
    job = make_job(client)
    token = begin(client, job)
    session_id = only_interview(client, job)["id"]
    assert client.get("/api/admin/generated", headers=client.admin).json()
    assert client.delete(f"/api/interviews/{session_id}", headers=client.admin).status_code == 204
    assert client.get(f"/api/interview/{token}").status_code == 404
    assert not client.rt.log_path(session_id).exists()
    assert client.get("/api/admin/generated", headers=client.admin).json() == []


def test_raw_cv_is_encrypted_and_needs_consent(client, monkeypatch):
    from cryptography.fernet import Fernet
    change = {"privacy": {"store_raw_cv": True}}
    assert client.patch("/api/admin/settings", json=change, headers=client.admin).status_code == 422
    key = Fernet.generate_key()
    monkeypatch.setenv("INTERVIEW_CV_KEY", key.decode())
    assert client.patch("/api/admin/settings", json=change, headers=client.admin).status_code == 200
    job = make_job(client)
    upload(client, job)
    raw = client.rt.raw_cv_path("x").parent
    assert not raw.exists()
    upload(client, job, consent_store_cv="true")
    [stored] = raw.iterdir()
    assert Fernet(key).decrypt(stored.read_bytes()) == CV.read_bytes()


def test_settings_update_validates_and_keeps_comments(client, project):
    url = "/api/admin/settings"
    patch = lambda body: client.patch(url, json=body, headers=client.admin)
    assert patch({"adaptive": {"alpha": 0.3}, "planner": {"budgets": {"junior": 5}}}).json()["values"]["adaptive"]["alpha"] == 0.3
    text = (project / "settings.yaml").read_text("utf-8")
    assert "# keep this comment" in text and "alpha: 0.3" in text
    for bad in ({"adaptive": {"alpha": 3}}, {"adaptive": {"tau_low": 0.9}}, {"adaptive": {"nope": 1}},
                {"paths": {"logs": "x"}}, {"nope": {}}, {"adaptive": 5}):
        assert patch(bad).status_code == 422, bad
    assert (project / "settings.yaml").read_text("utf-8") == text
    assert make_job(client) and client.rt.settings.planner.budgets["junior"] == 5


QUESTION = {"id": "new-1", "question": "What is a wheel file?", "skill": "Python", "domain": "", "tier": 1,
            "bloom_level": "remember", "reference_answers": ["A built package."], "key_points": [{"text": "A built package"}]}


def test_question_bank_crud_and_import(client):
    url, h = "/api/admin/questions", client.admin
    assert client.post(url, json=QUESTION, headers=h).json()["skill"] == "python"
    assert client.post(url, json=QUESTION, headers=h).status_code == 409
    assert client.post(url, json={**QUESTION, "id": "n2", "skill": "Juggling"}, headers=h).status_code == 422
    assert client.post(url, json={**QUESTION, "id": "a|b"}, headers=h).status_code == 422
    client.put(f"{url}/new-1", json={**QUESTION, "tier": 3}, headers=h)
    client.rt.reload()  # really saved, not only in memory
    assert client.rt.current.kb.questions.items["new-1"].tier == 3
    assert client.delete(f"{url}/new-1", headers=h).status_code == 204
    assert len(client.get(url, headers=h).json()) == 90
    csv = ("id,question,skill,domain,tier,bloom_level,reference_answers,key_points\n"
           "imp-1,Q,python,b,1,apply,r,a|b\nimp-2,Q,python,b,9,apply,r,a\npython-t1-1,Q,python,b,1,apply,r,a\n")
    send = lambda dry: client.post(f"{url}/import?dry_run={dry}", files={"file": ("q.csv", csv)}, headers=h).json()
    preview = send("true")
    assert (preview["valid"], preview["imported"], len(preview["errors"])) == (1, 0, 2)
    assert send("false")["imported"] == 1 and len(client.get(url, headers=h).json()) == 91


def test_generated_question_review(client):
    begin(client)
    h = client.admin
    [pending] = client.get("/api/admin/generated", headers=h).json()
    approved = client.post(f"/api/admin/generated/{pending['id']}/approve", json={}, headers=h).json()
    assert approved["source"] == "generated"
    assert client.get("/api/admin/questions?source=generated", headers=h).json() == [approved]
    assert client.post(f"/api/admin/generated/{pending['id']}/reject", headers=h).status_code == 409


def test_passages_and_reindex(client):
    h, url = client.admin, "/api/admin/passages"
    send = lambda name, skill: client.post(url, files={"file": (name, "Kotlin has null safety built into its types.")},
                                           data={"skill": skill, "title": "Null safety", "tier": "1"}, headers=h)
    assert send("../../evil.md", "Kotlin").json()["file"] == "kotlin--evil.md"
    assert send("evil.md", "Kotlin").status_code == 409
    assert send("x.md", "Juggling").status_code == 422
    assert client.get(f"{url}?skill=kotlin", headers=h).json() == []
    client.post("/api/admin/reindex", headers=h)
    assert client.get("/api/admin/reindex", headers=h).json()["state"] == "done"
    [passage] = client.get(f"{url}?skill=kotlin", headers=h).json()
    assert passage["title"] == "Null safety" and passage["tier"] == 1
    assert client.delete(f"{url}/kotlin--evil.md", headers=h).status_code == 204
    assert client.delete(f"{url}/kotlin--evil.md", headers=h).status_code == 404


def test_taxonomy_editing(client, project):
    h, url = client.admin, "/api/admin/taxonomy"
    entry = {"display": "Zig", "aliases": ["ziglang"], "domain": "systems"}
    assert client.put(f"{url}/zig", json=entry, headers=h).status_code == 200
    assert client.rt.current.taxonomy.normalise("ziglang").key == "zig"
    before = (project / "taxonomy.yaml").read_text("utf-8")
    assert before.startswith("# Canonical skills")
    assert client.put(f"{url}/other", json={**entry, "display": "Other"}, headers=h).status_code == 422
    assert (project / "taxonomy.yaml").read_text("utf-8") == before
    assert client.delete(f"{url}/python", headers=h).status_code == 409
    assert client.delete(f"{url}/zig", headers=h).status_code == 204
