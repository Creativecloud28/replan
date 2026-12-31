"""A real exam session on the website: 16,365 students, 934 exams, shared halls and two weeks of dates."""

import csv
import io

import pytest

from replan.agents import MOST_EXAMS_LISTED, intake, objection
from replan.checker import check
from replan.models import NO_SATURDAY, Situation
from replan.practice import interaction
from replan.real import FILE, load_real
from replan.server import REAL_EXAMPLES
from replan.solver import repair
from replan.table import read
from replan.workflow import _dispute
from tests.test_agents import FakeNetwork, closure, first_input
from tests.test_objections import heard, limit
from tests.test_server import answer, client, folder, names, wait  # noqa: F401
from tests.test_table import OWN

THURSDAY = ["Thu18-1", "Thu18-2", "Thu18-3"]


def report(page, said, now="Mon15-1"):
    reply = page.post("/api/runs", json={"report": said, "now": now})
    assert reply.status_code == 202, reply.text
    return wait(page, reply.json()["id"])


@pytest.fixture
def page(folder):  # noqa: F811
    page = client(folder)
    assert page.post("/api/timetable/real").status_code == 200
    return page


def test_the_packed_session_is_whole_and_starts_without_clashes():
    uni, timetable, bent = load_real()
    everyone = {s for e in uni.exams.values() for s in e.students}
    assert (len(everyone), len(uni.exams), len(uni.halls), len(uni.slots)) == (16_365, 934, 48, 36)
    assert set(timetable) == set(uni.exams) and len(uni.links) == 168 and {x.minutes for x in uni.exams.values()} == {60, 90, 120, 130, 150, 180}
    assert bent == {NO_SATURDAY} and check(uni, timetable, relaxed=bent) == []
    assert "Apache License" in (FILE.parent / "real-session-LICENSE.txt").read_text()


def test_a_report_becomes_a_repair_in_shared_halls(page):
    before = page.get("/api/state").json()
    assert before["real"] and before["dated"] and before["students"] == 16_365 and before["halls"][37]["shared"]
    assert before["sample"]["students"] == 540 and any(e["title"] == "No valid fix" for e in before["sample"]["examples"])
    assert next(s for s in before["slots"] if s["id"] == "Thu18-1")["day"] == "Thu 18"

    run = report(page, REAL_EXAMPLES[0]["report"])
    plans = run["waiting"]["options"]
    assert run["waiting"]["type"] == "plan" and {s for _, s in run["waiting"]["situation"]["closed_halls"]} == set(THURSDAY)
    uni, start, bent = load_real()
    hit = {e for e, b in start.items() if b.hall == "R37" and b.slot in THURSDAY}
    assert hit <= {c["exam"] for c in plans[0]["changes"]} and not any(c["new_hall"] == "Room 37" for c in plans[0]["changes"])

    done = answer(page, run, {"approve": True, "option": 1})
    after = page.get("/api/state").json()
    assert done["status"] == "applied" and after["version"] == 2 and len(done["notices"]) == len(plans[0]["changes"])
    assert done["applied"]["before"].keys() == {c["exam"] for c in plans[0]["changes"]}
    assert all(before["timetable"][e] == was for e, was in done["applied"]["before"].items())
    assert "exam (E" not in done["notices"][0]["message"]  # "Your Exam 160 (E160)", not "Your Exam 160 exam (E160)"

    rows = list(csv.DictReader(io.StringIO(page.get("/api/timetable.csv").text)))
    assert len(rows) == 934 and not any(r["Hall"] == "Room 37" and r["Date"] == "2007-01-18" for r in rows)


def test_the_first_choice_for_the_busiest_room_is_proven_best():
    uni, start, bent = load_real()
    shut = Situation(frozenset(("R37", s) for s in THURSDAY))
    plan = repair(uni, start, shut, bent, max_plans=1)[0]
    assert plan.proven_best and plan.students_new_time == 0 and plan.students_new_hall == 1432
    assert check(uni, plan.timetable, shut, start, bent) == []


def test_two_weeks_make_a_weekday_unclear(page):
    asked = report(page, "Room 37 is flooded all day Thursday.")
    assert asked["waiting"]["type"] == "question" and "date" in asked["waiting"]["question"]
    run = answer(page, asked, "Thursday 25 January")
    assert {s for _, s in run["waiting"]["situation"]["closed_halls"]} == {"Thu25-1", "Thu25-2", "Thu25-3"}


@pytest.mark.parametrize("said", ["Room 37 is shut on 18 January.", "Room 37 is shut on the 18th.", "Room 37 is shut on January 18.", "Room 37 is shut on Thurs 18th of Jan."])
def test_keyword_rules_read_dates(said):
    uni, _, _ = load_real()
    net = FakeNetwork(intake=[closure("R37", THURSDAY, said)])
    intake(net.llm(), uni, said, [], 0)
    body = net.requests[0][1]
    reply = interaction({**body, "system_instruction": "You are the intake agent.", "model": "practice"})
    assert '"Thu18-1", "Thu18-2", "Thu18-3"' in reply["steps"][0]["content"][0]["text"]


def test_the_agent_is_told_about_the_weeks_and_nobody_can_be_away():
    uni, _, _ = load_real()
    away = {"closures": [], "question": None, "absences": [{"invigilator": "nobody", "slots": ["Thu18-1"], "quote": "Dr Ade is ill"}]}
    net = FakeNetwork(intake=[away, {"closures": [], "absences": [], "question": "Which room is closed?"}])
    found, trace = intake(net.llm(), uni, "Dr Ade is ill on Thursday 18 January.", [], 0)
    assert found.question and [e["event"] for e in trace] == ["call", "rejected", "call", "answer"]
    assert "more than one week" in net.requests[0][1]["system_instruction"]


def test_an_objection_lists_only_the_exams_that_matter():
    uni, timetable, _ = load_real()
    options = [{"changes": [{"exam": "E365", "title": "Exam 365", "new_time": "t", "new_hall": "Room 9"}]}]
    net = FakeNetwork(intake=[heard(limit(exam="E5", rule="not_in", halls=["R9"], quote="Room 9"))])
    objection(net.llm(), uni, timetable, "Exam 5 can't be in Room 9", 0, options)
    assert {e["id"] for e in first_input(net.requests[0][1])["exams"]} == {"E365", "E5"}  # not E51, and not all 934
    assert len(timetable) > MOST_EXAMS_LISTED


def test_a_dispute_names_the_date():
    uni, _, _ = load_real()
    assert _dispute(uni, {"about": "R37", "slots": THURSDAY[:2]}).endswith("Is Room 37 closed on Thursday 18 January 09:00, 13:30?")


def test_the_session_is_kept_apart_from_the_sample(page):
    run = report(page, REAL_EXAMPLES[0]["report"])
    answer(page, run, {"approve": True, "option": 1})
    page.post("/api/timetable/real")  # already there, so nothing is lost
    assert page.get("/api/state").json()["version"] == 2
    page.post("/api/timetable/sample")
    back = page.get("/api/state").json()
    assert not back["real"] and not back["own"] and back["version"] == 1 and back["students"] == 540
    page.post("/api/timetable/real")
    assert page.get("/api/state").json()["version"] == 1  # a fresh copy


def test_an_own_file_can_share_halls():
    old, timetable, _ = read(OWN)  # without the column: no hall is shared
    assert not any(h.shared for h in old.halls.values())
    shared = OWN.replace("Hall,Seats,Step-free", "Hall,Seats,Step-free,Shared").replace("Sports Hall,120,yes", "Sports Hall,120,yes,yes")
    together = shared.replace("ART1,Art,Tue,13:00,Chapel,no,L. Moreau,a1 a2 b1", "ART1,Art,Tue,9:00,Sports Hall,no,L. Moreau,b1 b3")
    uni, timetable, _ = read(together)
    assert timetable["HIS1"].hall == timetable["ART1"].hall and timetable["HIS1"].slot == timetable["ART1"].slot
    with pytest.raises(ValueError, match="already has clashes"):
        read(together.replace("Sports Hall,120,yes,yes", "Sports Hall,120,yes,no"))
