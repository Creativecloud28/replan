"""big.py must agree with solver.py's exact model, which is the reference on anything small enough for it."""

import random

import pytest

from evals.scale import enlarge
from replan import solver
from replan.checker import check
from replan.models import (
    FLEXIBLE_RULES, NO_SATURDAY, ONE_DAY_NOTICE, Booking, Exam, Hall, Invigilator, Situation, Slot, University,
)
from replan.solver import SolverTimeout, _BigRepairer, _Repairer, _weights, build_timetable, explain, repair


def small_university(rng: random.Random):
    """A cramped week: halls of mixed sizes, some step-free, so that naming halls really matters."""
    halls = [Hall(f"H{n}", f"Hall {n}", rng.choice((10, 20, 20, 40)), rng.random() < 0.6) for n in range(4)] + [Hall("H9", "Hall 9", 40, True)]
    days = ("Mon", "Tue", "Wed", "Sat")
    slots = [Slot(f"{d}-{p}", n * 3 + p, f"2027-06-{7 + n:02}", d, f"{9 + 3 * p}:00") for n, d in enumerate(days) for p in range(3)]
    people = [Invigilator(f"P{n}", f"P{n}", rng.choice((3, 4, 5))) for n in range(8)]
    students = [f"S{n}" for n in range(60)]
    exams = [Exam(f"E{n:02}", f"E{n:02}", frozenset(rng.sample(students, rng.choice((3, 6, 10, 25)))), rng.choice((1, 1, 2)), rng.random() < 0.25)
             for n in range(11)]
    return University("u", {h.id: h for h in halls}, {s.id: s for s in slots}, {i.id: i for i in people}, {e.id: e for e in exams})


def disruption(uni, rng):
    closed = {(h, s) for h in rng.sample(sorted(uni.halls), rng.choice((1, 1, 2))) for s in uni.slots if rng.random() < 0.45}
    away = {(i, s) for i in rng.sample(sorted(uni.invigilators), rng.choice((0, 1))) for s in uni.slots if rng.random() < 0.5}
    relaxed = frozenset(r for r in (NO_SATURDAY, ONE_DAY_NOTICE) if rng.random() < 0.3)
    return Situation(frozenset(closed), frozenset(away), rng.choice((0, 0, 2, 4))), relaxed


def student_cost(uni, original, timetable):
    """What students feel: new times, then new halls. Worked out from the plan, not taken from either solver."""
    new_time, new_hall = _weights(uni)
    cost = 0
    for e, b in timetable.items():
        was, size = original[e], len(uni.exams[e].students)
        if b.slot != was.slot:
            earlier = uni.slots[b.slot].index < uni.slots[was.slot].index
            cost += new_time * size * (solver.EARLIER_PENALTY if earlier else 1)
        elif b.hall != was.hall:
            cost += new_hall * size
    return cost


@pytest.mark.parametrize("seed", range(40))
def test_same_answer_as_the_exact_model(seed):
    rng = random.Random(seed)
    original = None
    while original is None:  # some are too cramped to have any timetable
        uni = small_university(rng)
        try:
            original = build_timetable(uni, seconds=5)
        except (ValueError, SolverTimeout):
            pass
    for _ in range(4):
        situation, relaxed = disruption(uni, rng)
        exact = _Repairer(uni, original, situation, relaxed).solve(10)
        try:
            quick = _BigRepairer(uni, original, situation, relaxed).solve(10)
        except SolverTimeout:
            continue  # allowed: it could not staff the cheapest times, and says so instead of "impossible"
        assert (exact is None) == (quick is None)
        if exact:
            assert not check(uni, quick[0], situation, original, relaxed)
            assert exact[1] and quick[1]
            assert student_cost(uni, original, quick[0]) == student_cost(uni, original, exact[0])


def test_a_big_university_gets_real_checked_choices():
    uni, original = enlarge(4)
    assert solver._is_big(uni) and not check(uni, original)
    flood = Situation(frozenset(("GREAT", f"Wed-{p}") for p in (1, 2, 3)))
    plans = repair(uni, original, flood, seconds=30)
    assert len(plans) == 3
    for plan in plans:
        assert plan.proven_best and not check(uni, plan.timetable, flood, original)
    biggest = solver._largest_moved(uni, plans[0])
    assert plans[1].timetable[biggest].slot != plans[0].timetable[biggest].slot


def test_a_big_university_with_no_way_out_is_explained():
    uni, original = enlarge(3)
    big = [h.id for h in uni.halls.values() if h.capacity >= 270]
    leak = Situation(frozenset((h, "Fri-1") for h in big), now=12)
    assert repair(uni, original, leak) == []
    why = explain(uni, original, leak)
    assert why.possible and why.conflict and why.single_fixes <= FLEXIBLE_RULES
