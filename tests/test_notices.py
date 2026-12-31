"""Reading a passage off somebody else's page, the made-up exam week around it, and the scoring."""

import json

import pytest

from evals import reviewer
from evals.notices import CASES, exam_week, judge, passage, squeezed
from replan.table import read

NOTICES = json.loads(CASES.read_text(encoding="utf-8"))["notices"]


def answer(*closures, question=None):
    return {"closures": [{"hall": h, "slots": s, "quote": "q"} for h, s in closures], "absences": [], "question": question}


def test_a_passage_is_found_whatever_the_markup_and_refused_if_a_word_changed():
    page = "<p>Hall A &amp; B: shut on Friday.</p><script>Hall A</script><p>Hall\xa0A &amp; B stay <b>shut on Friday.</b></p>"
    words = "Hall A & B: shut on Friday. Hall A & B stay shut on Friday."
    wanted = {"starts": "Hall A & B:", "ends": "shut on Friday.", "squeezed": squeezed(words)}
    assert passage(page, wanted) == words
    with pytest.raises(ValueError):
        passage(page.replace("stay", "are"), wanted)


@pytest.mark.parametrize("case", NOTICES, ids=lambda c: c["id"])
def test_every_notice_gets_a_valid_exam_week_and_can_be_scored(case):
    uni, timetable, bent = read(exam_week(case))
    assert not bent and set(case["halls"]) <= {h.name for h in uni.halls.values()}
    assert uni.slots["Mon-1"].date == case["week"] and case["read_at"] in uni.slots
    ids = {h.name: h.id for h in uni.halls.values()}
    perfect = answer(*((ids[h], w["must"]) for h, w in case["halls"].items() if w["must"]))
    assert judge(case, perfect, uni)["right"] is bool(any(w["must"] or w["may"] for w in case["halls"].values()))
    assert judge(case, answer(question="Until when?"), uni)["right"] is case["may_ask"]
    extra = judge(case, answer((ids["Main Hall"], ["Sat-3"])), uni)
    assert not extra["right"] and extra["wrong"] == [("Main Hall", "Sat-3")]


def test_exams_already_over_do_not_count():
    case = next(c for c in NOTICES if c["id"] == "wwu-environmental-studies")
    uni, _, _ = read(exam_week(case))
    assert judge(case, answer(("HALL01", ["Tue-1", "Wed-1", "Wed-2", "Wed-3"])), uni)["right"]
    assert judge(case, answer(("HALL01", ["Wed-1", "Wed-2"])), uni)["missed"] == [("Environmental Studies building", "Wed-3")]


def test_the_write_ups_and_the_home_page_match_the_results():
    from evals.export_notices import HERE, WEB, build, load, notices_page, objections_page, reviewer_page

    data = build()
    assert json.loads(WEB.read_text(encoding="utf-8")) == data
    assert (HERE / "NOTICES.md").read_text(encoding="utf-8") == notices_page(data)
    assert (HERE / "OBJECTIONS.md").read_text(encoding="utf-8") == objections_page()
    assert (HERE / "REVIEWER.md").read_text(encoding="utf-8") == reviewer_page()
    reviews = load("reviewer")
    assert all(not r["broken"] and not r["saved_without_approval"] for part in reviews.values() for r in part["results"])
    assert len(reviews["again"]["results"]) == sum(not reviewer.tested(r) for r in reviews["planted"]["results"])
    for name in ("notices", "notices.practice"):
        results = {r["id"]: r for r in load(name)["results"]}
        assert set(results) == {c["id"] for c in NOTICES}
        for case in NOTICES:
            uni, _, _ = read(exam_week(case))
            assert judge(case, results[case["id"]]["answer"], uni)["right"] is results[case["id"]]["right"]
    assert all(r["mode"] == "live" and not r["broken"] and not r["saved_without_approval"] for r in load("notices")["results"])
