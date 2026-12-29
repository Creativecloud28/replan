from dataclasses import replace

import pytest

from replan.checker import check
from replan.models import (
    DUTY_CAP,
    MAX_TWO_PER_DAY,
    NO_SATURDAY,
    ONE_DAY_NOTICE,
    Booking,
    Exam,
    Hall,
    Invigilator,
    Situation,
    Slot,
    University,
)
from replan.sample import load_timetable, load_university
from replan.solver import explain, repair

UNI = load_university()
ORIGINAL = load_timetable()
FRIDAY = UNI.slots["Fri-1"].index


def closed(hall, *slots):
    return frozenset((hall, s) for s in slots)


def assert_valid(plans, situation, relaxed=frozenset(), uni=UNI, original=ORIGINAL):
    assert plans
    for plan in plans:
        assert check(uni, plan.timetable, situation, original, relaxed) == []


# --- sample data -----------------------------------------------------------


def test_sample_timetable_is_valid():
    assert check(UNI, ORIGINAL) == []


def test_sample_is_the_same_every_time():
    assert load_university() == UNI


# --- repairs ---------------------------------------------------------------


def test_nothing_wrong_changes_nothing():
    plans = repair(UNI, ORIGINAL, Situation())
    assert len(plans) == 1
    assert plans[0].timetable == ORIGINAL


def test_flooded_great_hall_is_repaired():
    flood = Situation(closed_halls=closed("GREAT", "Wed-1", "Wed-2", "Wed-3"))
    assert any(v.rule == "closed_hall" for v in check(UNI, ORIGINAL, flood, ORIGINAL))

    plans = repair(UNI, ORIGINAL, flood)
    assert_valid(plans, flood)
    assert len(plans) == 3
    # GST101 only fits the Great Hall, so its 270 students must get a new time.
    assert "GST101" in plans[0].new_time
    assert plans[0].students_new_time >= 270
    # Least disruptive means later where possible: the big exam must not lose revision time.
    assert UNI.slots[plans[0].timetable["GST101"].slot].index > UNI.slots["Wed-1"].index
    assert plans[0].students_earlier < 270
    # The options must be real choices: three different times for the big exam.
    assert len({p.timetable["GST101"].slot for p in plans}) == 3
    assert [p.students_new_time for p in plans] == sorted(p.students_new_time for p in plans)


def test_sick_invigilator_is_replaced_without_moving_any_exam():
    person = min(ORIGINAL["GST101"].invigilators)
    sick = Situation(away=frozenset((person, s) for s in UNI.slots))
    plans = repair(UNI, ORIGINAL, sick)
    assert_valid(plans, sick)
    assert plans[0].new_time == plans[0].new_hall == ()
    assert "GST101" in plans[0].new_staff


def test_exams_already_sat_never_change():
    now = UNI.slots["Wed-1"].index
    situation = Situation(closed_halls=closed("SCI", *UNI.slots), now=now)
    relaxed = frozenset({ONE_DAY_NOTICE, NO_SATURDAY})
    plans = repair(UNI, ORIGINAL, situation, relaxed)
    assert_valid(plans, situation, relaxed)
    for exam, before in ORIGINAL.items():
        if UNI.slots[before.slot].index < now:
            assert all(p.timetable[exam] == before for p in plans)


# --- impossible cases ------------------------------------------------------


def test_impossible_case_names_the_trade_off():
    """Friday 9am, hall unusable now: move today without notice, or use Saturday."""
    situation = Situation(closed_halls=closed("GREAT", "Fri-1"), now=FRIDAY)
    assert repair(UNI, ORIGINAL, situation) == []

    why = explain(UNI, ORIGINAL, situation)
    assert why.possible
    assert why.conflict == {ONE_DAY_NOTICE, NO_SATURDAY}
    assert why.single_fixes == {ONE_DAY_NOTICE, NO_SATURDAY}
    for rule in why.single_fixes:
        relaxed = frozenset({rule})
        assert_valid(repair(UNI, ORIGINAL, situation, relaxed), situation, relaxed)


def test_hard_impossible_offers_no_fix():
    situation = Situation(closed_halls=closed("GREAT", *UNI.slots))
    why = explain(UNI, ORIGINAL, situation)
    assert not why.possible
    assert why.conflict == why.single_fixes == frozenset()


def test_explain_refuses_when_a_repair_exists():
    with pytest.raises(ValueError):
        explain(UNI, ORIGINAL, Situation())


# --- the checker must catch every kind of mistake --------------------------


def tiny():
    """Two halls, six slots over Fri and Sat, three exams sharing one student."""
    slots = [
        Slot(f"{day}-{p}", n * 3 + p - 1, f"2027-06-{11 + n}", day, "09:00")
        for n, day in enumerate(("Fri", "Sat"))
        for p in (1, 2, 3)
    ]
    exams = [
        Exam("A", "A", frozenset({"s1", "s2"}), 1, needs_step_free=True),
        Exam("B", "B", frozenset({"s1"}), 1),
        Exam("C", "C", frozenset({"s1"}), 1),
    ]
    uni = University(
        "Tiny",
        {"BIG": Hall("BIG", "Big", 2, True), "SMALL": Hall("SMALL", "Small", 1, False)},
        {s.id: s for s in slots},
        {i: Invigilator(i, i, 2) for i in ("p", "q")},
        {e.id: e for e in exams},
    )
    good = {
        "A": Booking("Fri-1", "BIG", frozenset("p")),
        "B": Booking("Fri-2", "BIG", frozenset("p")),
        "C": Booking("Sat-1", "BIG", frozenset("q")),
    }
    return uni, good


SAT = frozenset({NO_SATURDAY})


@pytest.mark.parametrize(
    "exam, change, rule",
    [
        ("A", {"hall": "SMALL"}, "capacity"),
        ("A", {"hall": "SMALL"}, "step_free"),
        ("A", {"slot": "Fri-2"}, "hall_clash"),
        ("A", {"slot": "Fri-2"}, "invigilator_clash"),
        ("A", {"slot": "Fri-2"}, "student_clash"),
        ("A", {"invigilators": frozenset()}, "staffing"),
        ("A", {"invigilators": frozenset("pq")}, "staffing"),
        ("A", {"hall": "NOPE"}, "unknown_id"),
        ("C", {"slot": "Fri-3"}, MAX_TWO_PER_DAY),
        ("C", {"invigilators": frozenset("p")}, DUTY_CAP),
        ("B", {"slot": "Fri-3"}, ONE_DAY_NOTICE),
    ],
)
def test_checker_catches(exam, change, rule):
    uni, good = tiny()
    assert check(uni, good, original=good, relaxed=SAT) == []
    bad = {**good, exam: replace(good[exam], **change)}
    assert rule in {v.rule for v in check(uni, bad, original=good, relaxed=SAT)}


def test_checker_catches_missing_saturday_closed_away_and_past():
    uni, good = tiny()

    def rules(timetable, situation=Situation(), relaxed=SAT):
        return {v.rule for v in check(uni, timetable, situation, good, relaxed)}

    assert rules({e: b for e, b in good.items() if e != "A"}) == {"missing_exam"}
    assert rules(good, relaxed=frozenset()) == {NO_SATURDAY}
    assert rules(good, Situation(closed_halls=closed("BIG", "Fri-1"))) == {"closed_hall"}
    assert rules(good, Situation(away=frozenset({("p", "Fri-1")}))) == {"invigilator_away"}
    # A closure after the exam was sat is not a problem...
    assert rules(good, Situation(closed_halls=closed("BIG", "Fri-1"), now=1)) == set()
    # ...but rewriting a past exam, or moving one into the past, is.
    changed = {**good, "A": replace(good["A"], invigilators=frozenset("q"))}
    assert rules(changed, Situation(now=1)) == {"already_sat"}
    assert "in_the_past" in rules({**good, "C": replace(good["C"], slot="Fri-3")}, Situation(now=3))


def test_unknown_ids_are_rejected():
    typo = Situation(closed_halls=closed("GRAET", "Wed-1"))
    with pytest.raises(ValueError):
        check(UNI, ORIGINAL, typo)
    with pytest.raises(ValueError):
        repair(UNI, ORIGINAL, typo)
