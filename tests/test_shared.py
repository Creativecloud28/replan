"""Shared halls, exam lengths and linked exams. shared.py must agree with solver.py's exact model."""

import json
import random
from dataclasses import replace

import pytest

from evals.real import HERE, RELAXED, WEB, first_timetable, read, report, web_copy, worst_closures
from replan.checker import check
from replan.models import AFTER, APART, NO_SATURDAY, ONE_DAY_NOTICE, TOGETHER, Booking, Exam, Hall, Invigilator, Link, Situation, Slot, University
from replan.shared import SharedRepairer
from replan.solver import SolverTimeout, _BigRepairer, _Repairer, build_timetable, repair
from tests.test_big import disruption, student_cost


def small_university(rng: random.Random, all_shared: bool) -> University:
    halls = [Hall(f"H{n}", f"Hall {n}", rng.choice((12, 25, 45)), rng.random() < 0.7, shared=all_shared or rng.random() < 0.7) for n in range(2 if all_shared else 3)]
    halls.append(Hall("H9", "Hall 9", 30 if all_shared else 50, True, shared=True))
    days = ("Mon", "Tue", "Wed", "Sat")
    slots = [Slot(f"{d}-{p}", n * 3 + p, f"2027-06-{7 + n:02}", d, f"{9 + 3 * p}:00", minutes=rng.choice((0, 120, 180))) for n, d in enumerate(days) for p in range(3)]
    people = [Invigilator(f"P{n}", f"P{n}", rng.choice((4, 5, 6))) for n in range(9)]
    students = [f"S{n}" for n in range(60)]
    exams = [Exam(f"E{n:02}", f"E{n:02}", frozenset(rng.sample(students, rng.choice((2, 5, 9, 20)))), rng.choice((0, 1, 1, 2)), rng.random() < 0.2,
                  minutes=rng.choice((60, 120, 120, 180)), alone=rng.random() < 0.12) for n in range(12)]
    pairs = rng.sample([(a.id, b.id) for a in exams for b in exams if a.id < b.id], 4)
    links = tuple(Link(kind, a, b) for kind, (a, b) in zip((AFTER, APART, TOGETHER, AFTER), pairs)
                  if kind != TOGETHER or not {e.id: e for e in exams}[a].students & {e.id: e for e in exams}[b].students)
    return University("u", {h.id: h for h in halls}, {s.id: s for s in slots}, {i.id: i for i in people}, {e.id: e for e in exams}, links)


@pytest.mark.parametrize("seed", range(40))
def test_same_answer_as_the_exact_model(seed):
    rng = random.Random(1000 + seed)
    original = None
    while original is None:  # some are too cramped to have any timetable
        uni = small_university(rng, all_shared=seed % 2 == 1)  # half of them, so that counting seats is tested too
        try:
            original = build_timetable(uni, seconds=5)
        except (ValueError, SolverTimeout):
            pass
    assert not check(uni, original)
    for _ in range(4):
        situation, relaxed = disruption(uni, rng)
        exact, quick = _Repairer(uni, original, situation, relaxed).solve(10), _BigRepairer(uni, original, situation, relaxed)
        assert isinstance(quick.steps, SharedRepairer)
        try:
            quick = quick.solve(10)
        except SolverTimeout:
            continue  # allowed: it could not staff the cheapest times, and says so instead of "impossible"
        assert (exact is None) == (quick is None)
        if exact:
            assert not check(uni, quick[0], situation, original, relaxed)
            assert not check(uni, exact[0], situation, original, relaxed)
            assert exact[1] and quick[1]
            assert student_cost(uni, original, quick[0]) == student_cost(uni, original, exact[0])


def test_the_checker_knows_the_new_rules():
    halls = {"BIG": Hall("BIG", "Big", 10, True, shared=True), "OWN": Hall("OWN", "Own", 10, True)}
    slots = {f"Mon-{n}": Slot(f"Mon-{n}", n, "2027-06-07", "Mon", f"{9 + n}:00", minutes=120) for n in (0, 1)}
    exams = {e: Exam(e, e, frozenset(f"{e}{n}" for n in range(6 if e == "C" else 4)), 0) for e in "ABC"}
    uni = University("u", halls, slots, {}, exams)
    here = lambda **where: {e: Booking(s, h, frozenset()) for e, (s, h) in ({"A": ("Mon-0", "BIG"), "B": ("Mon-0", "BIG"), "C": ("Mon-1", "BIG")} | where).items()}
    broken = lambda uni, timetable: {v.rule for v in check(uni, timetable)}
    assert not broken(uni, here())
    assert broken(uni, here(C=("Mon-0", "BIG"))) == {"capacity"}
    assert broken(uni, here(A=("Mon-0", "OWN"), B=("Mon-0", "OWN"))) == {"hall_clash"}
    assert broken(replace(uni, exams=exams | {"A": replace(exams["A"], alone=True)}), here()) == {"hall_clash"}
    assert broken(replace(uni, exams=exams | {"A": replace(exams["A"], minutes=180)}), here()) == {"too_long"}
    linked = lambda kind, a, b: broken(replace(uni, links=(Link(kind, a, b),)), here())
    assert linked(AFTER, "C", "A") == linked(TOGETHER, "A", "B") == linked(APART, "A", "C") == set()
    assert (linked(AFTER, "A", "C"), linked(AFTER, "A", "B"), linked(TOGETHER, "A", "C"), linked(APART, "A", "B")) == ({"order"}, {"order"}, {"together"}, {"apart"})


def competition_file(rng: random.Random) -> str:
    """A made-up file in the format of the 2007 competition, since the real ones are not in this repository."""
    exams = [f"{rng.choice((60, 120))}, " + ", ".join(str(s) for s in rng.sample(range(6000), rng.choice((5, 20, 60)))) for _ in range(40)]
    times = [f"{4 + d:02}:06:2007, {t}:00, {m}, 0" for d in range(5) for t, m in (("09:30", 180), ("14:00", 60 if d == 2 else 120))]
    return "\r\n".join([f"[Exams:{len(exams)}]", *exams, f"[Periods:{len(times)}]", *times, "[Rooms:3]", "150, 0", "90, 0", "60, 5",
                        "[PeriodHardConstraints]", "3, AFTER, 1", "5, EXCLUSION, 6", "[RoomHardConstraints]", "2, ROOM_EXCLUSIVE",
                        "[InstitutionalWeightings]", "TWOINAROW, 7"])


def test_a_competition_file_is_read_timetabled_and_repaired():
    uni = read(competition_file(random.Random(3)), "made up")
    assert (len(uni.exams), len(uni.halls), len(uni.slots)) == (40, 3, 10)
    assert uni.slots["T0"].day == "Mon" and uni.slots["T5"].minutes == 60 and uni.exams["E2"].alone
    assert uni.links == (Link(AFTER, "E3", "E1"), Link(APART, "E5", "E6"))
    start = first_timetable(uni)
    assert start == first_timetable(uni) and not check(uni, start, relaxed=RELAXED)
    solved = 0
    for _, _, situation in worst_closures(uni, start):
        plans = repair(uni, start, situation, RELAXED)
        solved += bool(plans)
        assert all(not check(uni, p.timetable, situation, start, RELAXED) for p in plans)
    assert solved


def test_the_published_real_results_match_the_site():
    data = json.loads((HERE / "results" / "real.json").read_text(encoding="utf-8"))
    assert json.loads(WEB.read_text(encoding="utf-8")) == web_copy(data)
    assert (HERE / "REAL.md").read_text(encoding="utf-8") == report(data)
