"""Loading your own timetable: the file, and what the server does with it."""

import re

import pytest
from test_server import answer, client, folder, wait  # noqa: F401

from replan.checker import check
from replan.sample import load_timetable, load_university
from replan.table import BadTable, read, write

SAMPLE = write(load_university(), load_timetable())

OWN = """WEEK
Monday,2027-01-11
Start times,9:00,13:00,17:00

HALLS
Hall,Seats,Step-free
Sports Hall,120,yes
Chapel,80,no
Room 12,40,yes

INVIGILATORS
Name,Most duties
J. Okafor,6
Priya Nair,6
L. Moreau,6
T. Sato,6

EXAMS
Code,Title,Day,Start,Hall,Needs step-free,Invigilators,Students
HIS1,History,Tuesday,9:00,Sports Hall,no,J. Okafor; Priya Nair,a1 a2 a3 a4 a5
ART1,Art,Tue,13:00,Chapel,no,L. Moreau,a1 a2 b1
MAT1,Maths,Wed,09:00,Sports Hall,yes,T. Sato,a1 a3 b1 b2
CHE1,Chemistry,Thu,09:00,Room 12,no,Priya Nair,a4 a5 b2
"""


def test_the_sample_survives_a_round_trip():
    uni, timetable, bent = read(SAMPLE)
    assert write(uni, timetable) == SAMPLE and not bent
    before = load_university()
    assert {e: x.students for e, x in uni.exams.items()} == {e: x.students for e, x in before.exams.items()}
    assert not check(uni, timetable)


def test_spreadsheet_quirks_are_fine():
    padded = "\ufeff" + "\r\n".join(line + ",,," for line in OWN.replace("yes", "Yes").split("\n"))
    assert read(padded)[1] == read(OWN)[1]


def test_flexible_rules_already_broken_are_noted_not_refused():
    uni, timetable, bent = read(OWN.replace("Thu,09:00", "Sat,09:00"))
    assert bent == {"no_saturday"}


@pytest.mark.parametrize("change, says", [
    (("WEEK\n", "NOTHING\n"), "no WEEK heading"),
    (("2027-01-11", "2027-01-12"), "not a Monday"),
    (("9:00,13:00,17:00", "9:00,13:00"), "three start times"),
    (("Chapel,80", "Sports Hall,80"), "listed twice"),
    (("Chapel,80", "Chapel,lots"), "whole number"),
    (("J. Okafor,6", "=HYPERLINK(1),6"), "isn't a name"),
    (("Tue,13:00", "Sun,13:00"), "isn't one of this week's times"),
    (("13:00,Chapel", "13:00,Barn"), "isn't under HALLS"),
    (("no,L. Moreau", "no,Nobody"), "isn't under INVIGILATORS"),
    (("a4 a5 b2", ""), "no students"),
    (("CHE1", "HIS1"), "listed twice"),
    (("Hall,Seats,Step-free", "Seats,Hall,Step-free"), "columns under HALLS"),
    (("Tue,13:00,Chapel", "Tue,9:00,Chapel"), "a1 at Tue 09:00 sits ART1, HIS1"),
    (("Chapel,80", "Chapel,2"), "Chapel seats 2"),
])
def test_mistakes_are_explained_in_plain_words(change, says):
    assert change[0] in OWN
    with pytest.raises(BadTable) as error:
        read(OWN.replace(*change, 1))
    assert says in str(error.value) and not re.search(r"HALL\d|INV\d", str(error.value))


def test_repair_your_own_timetable_and_go_back(folder):  # noqa: F811
    page = client(folder)
    assert page.get("/api/timetable.csv").text == SAMPLE
    assert page.post("/api/timetable", json={"csv": "hello"}).status_code == 422
    assert page.get("/api/state").json()["own"] is False  # a refused file changes nothing

    assert page.post("/api/timetable", json={"csv": OWN}).json() == {"exams": 4, "students": 7, "bent": []}
    world = page.get("/api/state").json()
    assert world["own"] and len(world["exams"]) == 4 and world["sample"]["students"] == 540
    flood = world["examples"][0]
    assert flood["report"] == "Burst pipe - Sports Hall is under water and shut all day Wednesday."

    run = wait(page, page.post("/api/runs", json={"report": flood["report"], "now": flood["now"]}).json()["id"])
    assert run["waiting"]["type"] == "plan", run
    done = answer(page, run, {"approve": True, "option": 1})
    assert done["status"] == "applied"
    repaired = page.get("/api/timetable.csv").text
    uni, timetable, _ = read(repaired)
    assert (timetable["MAT1"].slot, timetable["MAT1"].hall) != ("Wed-1", "HALL01") and timetable["HIS1"] == read(OWN)[1]["HIS1"]

    again = client(folder)  # another visitor
    assert again.get("/api/state").json()["own"] is False
    restarted = client(folder)
    restarted.cookies = page.cookies
    kept = restarted.get("/api/state").json()
    assert kept["own"] and kept["version"] == 2  # a restart keeps it

    assert page.post("/api/timetable/sample").status_code == 200
    home = page.get("/api/state").json()
    assert not home["own"] and home["version"] == 1 and page.get("/api/timetable.csv").text == SAMPLE


def test_keyword_rules_tell_similar_names_apart():
    from replan.practice import _intake
    data = {"clarifications": [], "current_slot": "Mon-1", "slots": [{"id": "Tue-1", "date": "2027-01-12", "day": "Tue", "start": "09:00"}],
            "halls": [{"id": "A", "name": "Great Hall"}, {"id": "B", "name": "Great Hall 2"}],
            "invigilators": [{"id": "P", "name": "A. Bello"}, {"id": "Q", "name": "C. Bello"}, {"id": "R", "name": "T. Sato"}]}
    said = _intake({**data, "report": "Great Hall 2 is shut on Tuesday. C. Bello and Sato are ill."})
    assert [c["hall"] for c in said["closures"]] == ["B"]
    assert [a["invigilator"] for a in said["absences"]] == ["Q", "R"]
