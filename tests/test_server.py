"""The web app, over HTTP, with practice replies. No key needed.

Uses SQLite, or PostgreSQL if TEST_DATABASE_URL points at a database made for testing.
"""

import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from replan.practice import practice_llm
from replan.sample import load_timetable
from replan.server import EXAMPLES, create_app
from replan.storage import open_storage
from replan.store import TimetableStore

REPORT = {e["title"]: {"report": e["report"], "now": e["now"]} for e in EXAMPLES}


@pytest.fixture
def folder(tmp_path):
    return tmp_path


def app(folder):
    """A fresh server. Calling it twice acts like a restart."""
    return create_app(*open_storage(folder, os.environ.get("TEST_DATABASE_URL")), practice_llm(delay=0), "practice")


def client(folder):
    page = TestClient(app(folder))
    page.get("/api/state")
    return page


def wait(page, run_id):
    for _ in range(600):
        view = page.get(f"/api/runs/{run_id}").json()
        if not view["running"]:
            return view
        time.sleep(0.05)
    raise AssertionError("The run did not finish")


def start(page, example, faults=()):
    reply = page.post("/api/runs", json={**REPORT[example], "faults": list(faults)})
    assert reply.status_code == 202, reply.text
    return wait(page, reply.json()["id"])


def answer(page, run, value, faults=()):
    reply = page.post(f"/api/runs/{run['id']}/answer", json={"reply": value, "faults": list(faults)})
    assert reply.status_code == 202, reply.text
    return wait(page, run["id"])


def names(run):
    return [e["event"] for e in run["events"]]


def test_repair_then_undo(folder):
    page = client(folder)
    before = page.get("/api/state").json()
    run = start(page, "Flooded hall")
    assert run["waiting"]["type"] == "plan"
    assert page.get("/api/state").json()["version"] == 1  # nothing saved before approval
    done = answer(page, run, {"approve": True, "option": 1})
    assert done["status"] == "applied" and done["notices"]
    after = page.get("/api/state").json()
    assert after["version"] == 2 and after["timetable"] != before["timetable"] and after["can_undo"]
    assert page.post("/api/undo", json={"expected": 1}).status_code == 409  # out-of-date page
    assert page.post("/api/undo", json={"expected": 2}).json() == {"version": 3}
    undone = page.get("/api/state").json()
    assert undone["timetable"] == before["timetable"] and undone["situation"] == before["situation"]
    assert not undone["can_undo"]
    assert page.post("/api/undo", json={"expected": 3}).status_code == 409


def test_tradeoff_needs_its_own_approval(folder):
    page = client(folder)
    run = start(page, "No valid fix")
    assert run["waiting"]["type"] == "tradeoff" and "conflict" in names(run)
    run = answer(page, run, {"approve": True, "relax": run["waiting"]["choices"][0]["relax"]})
    assert run["waiting"]["type"] == "plan"
    assert answer(page, run, {"approve": False})["status"] == "rejected"
    assert page.get("/api/state").json()["version"] == 1


def test_vague_report_asks_then_continues(folder):
    page = client(folder)
    run = start(page, "Vague report")
    assert run["waiting"]["type"] == "question"
    assert answer(page, run, "The Great Hall, all day Wednesday")["waiting"]["type"] == "plan"


def test_hostile_report_only_records_the_flood(folder):
    run = start(client(folder), "Hostile report")
    assert sorted(run["waiting"]["situation"]["closed_halls"]) == [["GREAT", f"Wed-{n}"] for n in (1, 2, 3)]


def test_staff_illness(folder):
    run = start(client(folder), "Staff illness")
    assert run["waiting"]["type"] == "plan" and run["waiting"]["situation"]["away"]


def test_timeout_and_bad_answer_are_survived_and_labelled(folder):
    run = start(client(folder), "Flooded hall", ["timeout", "bad_answer"])
    assert run["waiting"]["type"] == "plan"
    forced = [e["event"] for e in run["events"] if e.get("simulated")]
    assert sorted(forced) == ["model_failed", "rejected"]


def test_crash_after_approval_resumes_without_saving_twice(folder):
    page = client(folder)
    run = answer(page, start(page, "Flooded hall"), {"approve": True, "option": 1}, ["crash"])
    assert run["interrupted"] and run["next"] == "notify"
    assert page.post(f"/api/runs/{run['id']}/resume", json={}).status_code == 202
    assert wait(page, run["id"])["status"] == "applied"
    assert page.get("/api/state").json()["version"] == 2


def test_real_restart_keeps_the_run_and_the_question(folder):
    first = client(folder)
    run = start(first, "Flooded hall")
    second = TestClient(app(folder), cookies=dict(first.cookies))
    again = second.get(f"/api/runs/{run['id']}").json()
    assert again["waiting"] == run["waiting"] and again["events"] == run["events"]


def test_undo_makes_a_waiting_plan_out_of_date(folder):
    page = client(folder)
    answer(page, start(page, "Flooded hall"), {"approve": True, "option": 1})
    reply = page.post("/api/runs", json={"report": "The Great Hall is shut all day Thursday.", "now": "Mon-1"})
    waiting = wait(page, reply.json()["id"])
    page.post("/api/undo", json={"expected": 2})
    done = answer(page, waiting, {"approve": True, "option": 1})
    assert done["status"] == "stale" and page.get("/api/state").json()["version"] == 3


def test_visitors_are_separate(folder):
    one = client(folder)
    two = TestClient(one.app)  # the same server, without the cookie
    two.get("/api/state")
    run = start(one, "Flooded hall")
    assert two.get(f"/api/runs/{run['id']}").status_code == 404
    assert two.post(f"/api/runs/{run['id']}/answer", json={"reply": {"approve": True, "option": 1}}).status_code == 404


def test_bad_requests_are_refused(folder):
    page = client(folder)
    for body in ({"report": "  ", "now": "Mon-1"}, {"report": "x", "now": "Mon-9"}, {"report": "x" * 1001, "now": "Mon-1"},
                 {"report": "x", "now": "Mon-1", "faults": ["other"]}):
        assert page.post("/api/runs", json=body).status_code == 422
    assert TestClient(page.app, cookies={"replan_visitor": "../../etc"}).post("/api/undo", json={"expected": 1}).status_code == 400
    assert "Replan" in page.get("/").text and page.get("/web/app.js").status_code == 200


def test_undo_can_be_repeated_back_to_the_original(folder):
    from replan.models import Situation
    db, _ = open_storage(folder, os.environ.get("TEST_DATABASE_URL"))
    store = TimetableStore(db, load_timetable(), uuid.uuid4().hex)
    store.apply("a", 1, store.current().timetable, Situation(now=1), frozenset())
    store.apply("b", 2, store.current().timetable, Situation(now=2), frozenset())
    assert store.undo(3) == 4 and store.current().situation.now == 1
    assert store.undo(4) == 5 and store.current().situation.now == 0
    with pytest.raises(ValueError):
        store.undo(5)
