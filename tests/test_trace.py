"""The trace shows what agents really concluded, and keeps failures on record."""

import pytest

from replan.agents import intake
from replan.llm import AgentUnavailable
from replan.sample import load_university

from fastapi.testclient import TestClient
from test_agents import FakeNetwork
from test_server import answer, app, client, start, wait
from test_usage import Site

REPORT = "The Great Hall is flooded on Friday morning."
GOOD = {"orders": [], "closures": [{"hall": "GREAT", "slots": ["Fri-1"], "quote": "Great Hall is flooded"}], "absences": [], "question": None}
MADE_UP = {**GOOD, "closures": [{**GOOD["closures"][0], "quote": "the hall burned down"}]}


def test_the_conclusion_is_the_agents_own_answer():
    _, trace = intake(FakeNetwork(intake=[GOOD]).llm(), load_university(), REPORT, [], 0)
    assert [e["event"] for e in trace] == ["call", "answer"]
    assert trace[1]["answer"] == GOOD and trace[1]["recovered_from"] == []


def test_a_rejected_answer_is_kept_and_the_recovery_is_marked():
    _, trace = intake(FakeNetwork(intake=[503, MADE_UP, GOOD]).llm(), load_university(), REPORT, [], 0)
    assert [e["event"] for e in trace] == ["model_failed", "call", "rejected", "call", "answer"]
    assert "the hall burned down" in trace[2]["said"] and "not in the report" in trace[2]["why"]
    assert trace[4]["answer"] == GOOD and trace[4]["recovered_from"] == ["model_failed", "rejected"]


def test_giving_up_keeps_what_was_tried_and_claims_no_answer():
    with pytest.raises(AgentUnavailable) as caught:
        intake(FakeNetwork(intake=[MADE_UP, MADE_UP]).llm(), load_university(), REPORT, [], 0)
    # The other two models are asked as well, and don't reply here.
    assert [e["event"] for e in caught.value.trace] == ["call", "rejected", "call", "rejected", "model_failed", "model_failed"]


def test_every_agent_shows_a_conclusion_and_each_tested_rule(tmp_path):
    run = start(client(tmp_path), "No valid fix")
    said = {e["agent"]: e["answer"] for e in run["events"] if e["event"] == "answer"}
    assert said["intake"]["closures"][0]["quote"] and said["impact"]["severity"]
    assert said["negotiator"]["relax"] == run["waiting"]["relax"]
    tested = [e["input"]["rules"] for e in run["events"] if e["event"] == "tool"]
    assert sorted(tested) == sorted(c["relax"] for c in run["waiting"]["choices"])


def test_a_resumed_run_says_so_even_after_a_restart(tmp_path):
    page = client(tmp_path)
    run = start(page, "Flooded hall", ["crash"])
    page.post(f"/api/runs/{run['id']}/resume", json={})
    run = wait(page, run["id"])
    assert [e["next"] for e in run["events"] if e["event"] == "resumed"] == ["assess"]
    later = TestClient(app(tmp_path), cookies=dict(page.cookies)).get(f"/api/runs/{run['id']}").json()
    assert later["events"] == run["events"]


def test_failures_behind_a_switch_or_fallback_survive_a_restart(tmp_path):
    site = Site(tmp_path)
    page = site.visitor()
    waiting = start(page, "Flooded hall")
    site.gemini.down = True
    done = answer(page, waiting, {"approve": True, "option": 1})  # plain code writes the notices
    switched = start(page, "Vague report")
    assert "fallback" in [e["event"] for e in done["events"]]
    assert "switched" in [e["event"] for e in switched["events"]]
    site.boot()
    again = site.visitor(cookies=dict(page.cookies))
    for run in (done, switched):
        assert [e for e in run["events"] if e["event"] == "model_failed"]
        assert again.get(f"/api/runs/{run['id']}").json()["events"] == run["events"]


def test_a_run_records_when_it_began_so_the_page_can_time_it(tmp_path):
    page = client(tmp_path)
    assert page.get("/api/state").json()["students"] == 540
    run = start(page, "Flooded hall")
    assert run["events"][0]["event"] == "started" and [e["event"] for e in run["events"]].count("started") == 1
