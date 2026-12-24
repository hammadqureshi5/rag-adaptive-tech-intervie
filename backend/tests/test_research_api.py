"""Research endpoints. Runs that need no models execute for real, as separate processes."""
import csv
import io
import json
import time

import pytest

from app.scoring.calibration import Calibrator
from tests.test_api import client, project  # noqa: F401  (shared fixtures)

URL = "/api/research"


@pytest.fixture
def lab(client, project):  # noqa: F811
    raw = (project / "settings.yaml").read_text("utf-8")
    client.rt.settings.paths.evaluation_data = str(project)
    client.rt.settings.paths.evaluation_results = str(project / "results")
    client.app.state.runs.root = project / "results"
    (project / "settings.yaml").write_text(raw, "utf-8")
    client.get_json = lambda path: client.get(URL + path, headers=client.admin).json()
    return client


def wait(lab, run_id):
    for _ in range(600):
        run = lab.get_json(f"/runs/{run_id}")
        if run["status"] != "running":
            return run
        time.sleep(0.1)
    raise AssertionError("timeout")


def fake_run(project, run_id, script, synthetic=False, **files):  # noqa: F811
    folder = project / "results" / run_id
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"id": run_id, "script": script, "status": "completed", "error": None,
                                                 "started_at": "2026-12-24T10:00:00+00:00", "finished_at": None, "options": {}}))
    (folder / "summary.json").write_text(json.dumps({"synthetic": synthetic, "tables": [], "plots": [], "notes": []}))
    for name, text in files.items():
        (folder / name.replace("__", ".")).write_text(text, "utf-8")
    return run_id


def test_a_real_run_produces_tables_and_downloads(lab):
    run = lab.post(f"{URL}/runs", json={"script": "adaptive", "simulate": 20}, headers=lab.admin).json()
    assert lab.post(f"{URL}/runs", json={"script": "adaptive"}, headers=lab.admin).status_code == 409
    done = wait(lab, run["id"])
    assert done["status"] == "completed", done["log"]
    assert "adaptive_simulation.csv" in done["files"] and "adaptive_simulation.tex" in done["files"]
    assert done["summary"]["tables"][0]["rows"]
    file = lab.get(f"{URL}/runs/{run['id']}/files/adaptive_simulation.tex", headers=lab.admin)
    assert "\\toprule" in file.text
    assert lab.get(f"{URL}/runs/{run['id']}/files/run.json", headers=lab.admin).status_code == 404
    assert lab.get(f"{URL}/runs/..%2F..%2Fx/files/a.csv", headers=lab.admin).status_code == 404


def test_a_failing_run_shows_a_readable_reason(lab, project):  # noqa: F811
    assert lab.post(f"{URL}/runs", json={"script": "scoring"}, headers=lab.admin).status_code == 422
    upload = lab.post(f"{URL}/data/scoring_dataset.csv", files={"file": ("x.csv", "participant_id,answer\n1,a\n")}, headers=lab.admin)
    assert upload.json() == {"rows": 1}
    assert lab.post(f"{URL}/data/evil.csv", files={"file": ("x.csv", "a\n")}, headers=lab.admin).status_code == 404
    run = lab.post(f"{URL}/runs", json={"script": "scoring"}, headers=lab.admin).json()
    done = wait(lab, run["id"])
    assert done["status"] == "failed" and "missing column(s): question_id" in done["error"]


def test_cancel(lab):
    run = lab.post(f"{URL}/runs", json={"script": "adaptive", "simulate": 5000}, headers=lab.admin).json()
    assert lab.post(f"{URL}/runs/{run['id']}/cancel", headers=lab.admin).status_code == 202
    assert wait(lab, run["id"])["status"] == "cancelled"
    assert lab.post(f"{URL}/runs/{run['id']}/cancel", headers=lab.admin).status_code == 409


def test_calibration_is_applied_but_never_from_synthetic_data(lab, project):  # noqa: F811
    Calibrator("linear", slope=0.5, intercept=0.1, n_train=300).save(project / "c.json")
    calibration = (project / "c.json").read_text()
    bad = fake_run(project, "scoring-20261224-100000", "scoring", synthetic=True, calibration__json=calibration)
    good = fake_run(project, "scoring-20261224-100001", "scoring", calibration__json=calibration)
    use = lambda run: lab.post(f"{URL}/runs/{run}/use-calibration", headers=lab.admin)
    assert use(bad).status_code == 409 and not lab.rt.current.scorer.calibrated
    before = lab.rt.digest
    assert use(good).json() == {"calibrated": True}
    assert lab.rt.digest != before  # old sessions stay pinned to the uncalibrated version
    assert lab.delete(f"{URL}/calibration", headers=lab.admin).status_code == 204
    assert not lab.rt.current.scorer.calibrated and lab.rt.digest == before


ITEMS = [{"item_id": f"Q00{i}", "question": "q", "reference_answer": "r", "key_points": ["k"], "skill": "s", "job_title": "t",
          "job_context": "", "cv_evidence": ""} for i in (1, 2)]
KEY = "item_id,pair,mode,source,model,target_tier,cv,job\nQ001,1,hybrid,generated,m,2,a,b\nQ002,1,bank_only,bank,,2,a,b\n"
RATING = {"rater": "R1", "correctness": 5, "relevance": 4, "clarity": 4, "difficulty": 2, "factual_error": False}


def test_blinded_rating_and_scoring(lab, project):  # noqa: F811
    set_id = fake_run(project, "generation_export-20261224-100000", "generation_export", items__json=json.dumps(ITEMS), key__csv=KEY)
    url = f"{URL}/rating-sets/{set_id}"
    put = lambda item, **c: lab.put(f"{url}/items/{item}", json={**RATING, **c}, headers=lab.admin).status_code
    assert [put("Q001"), put("Q009"), put("Q001", clarity=6), put("Q001", difficulty=4)] == [204, 404, 422, 422]
    assert put("Q001", correctness=3) == 204  # changing one's mind replaces the rating
    items = lab.get_json(f"/rating-sets/{set_id}/items?rater=R1")
    assert items[0]["rating"]["correctness"] == 3 and items[1]["rating"] is None
    assert lab.get_json(f"/rating-sets/{set_id}/items?rater=R2")[0]["rating"] is None
    assert not any(word in json.dumps(items) for word in ("hybrid", "bank_only", "target_tier"))

    sheet = ("item_id,rater,correctness,relevance,clarity,difficulty,factual_error,comment\n"
             "Q002,R2,4,4,4,2,0,fine\nQ002,R3,9,4,4,2,0,\nQ404,R2,4,4,4,2,0,\nQ001,,,,,,,\n")
    result = lab.post(f"{url}/import", files={"file": ("r.csv", sheet)}, headers=lab.admin).json()
    assert result["imported"] == 1 and len(result["errors"]) == 2
    exported = list(csv.DictReader(io.StringIO(lab.get(f"{url}/ratings.csv", headers=lab.admin).content.decode("utf-8-sig"))))
    assert {(r["item_id"], r["rater"], r["factual_error"]) for r in exported} == {("Q001", "R1", "0"), ("Q002", "R2", "0")}
    [listed] = lab.get_json("/rating-sets")
    assert listed["items"] == 2 and listed["raters"] == {"R1": 1, "R2": 1}

    run = lab.post(f"{URL}/runs", json={"script": "generation_score", "rating_set": set_id}, headers=lab.admin).json()
    done = wait(lab, run["id"])
    assert done["status"] == "completed", done["log"]
    assert [r[0] for r in done["summary"]["tables"][0]["rows"]] == ["hybrid", "bank_only"]


def test_model_check(client):  # noqa: F811
    reply = client.post("/api/admin/test-model", headers=client.admin).json()
    assert reply["ok"] and reply["skills"] == ["Python", "Docker"]
