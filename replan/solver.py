"""Timetable repair with OR-Tools CP-SAT.

repair()  finds up to N valid timetables, smallest disruption first.
explain() is for when none exists: it finds the flexible rules that conflict.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .big import BigRepairer
from .models import (
    AFTER,
    APART,
    DUTY_CAP,
    FLEXIBLE_RULES,
    MAX_EXAMS_PER_DAY,
    MAX_TWO_PER_DAY,
    NO_SATURDAY,
    NOTICE_SLOTS,
    ONE_DAY_NOTICE,
    Booking,
    Situation,
    Timetable,
    University,
    validate_inputs,
)
from .shared import SharedRepairer

# A judgement, not a fact: moving earlier takes away revision time, so it costs double.
EARLIER_PENALTY = 2

# Above this many choices of (exam, time, person or hall), big.py takes over. The sample has 8,568.
BIG = 15_000


def _weights(uni: University) -> tuple[int, int]:
    """Cost per student of a new time and of a new hall. One of the first outweighs every possible
    one of the second, and one of the second outweighs changing every invigilator."""
    seats = sum(len(x.students) for x in uni.exams.values())
    staff_total = sum(x.invigilators_needed for x in uni.exams.values())
    hall_weight = staff_total + 1
    return seats * hall_weight + staff_total + 1, hall_weight


class SolverTimeout(RuntimeError):
    """Ran out of time without an answer. This does NOT mean 'impossible'."""


@dataclass(frozen=True)
class Plan:
    timetable: dict[str, Booking]
    new_time: tuple[str, ...]  # exams whose slot changed
    new_hall: tuple[str, ...]  # exams that kept their slot but changed hall
    new_staff: tuple[str, ...]  # exams whose only change is invigilators
    students_new_time: int  # distinct students with at least one new exam time
    students_earlier: int  # distinct students with an exam moved earlier, so less time to revise
    students_new_hall: int  # distinct students whose only change is a hall
    proven_best: bool  # False if time ran out before it was proven that no repair moves students less


@dataclass(frozen=True)
class Explanation:
    conflict: frozenset[str]  # flexible rules that cannot all hold; empty if hard-impossible
    single_fixes: frozenset[str]  # relaxing any one of these alone makes a repair possible
    possible: bool  # False if no repair exists even with every flexible rule relaxed


class _Model:
    def __init__(
        self,
        uni: University,
        original: Timetable | None,
        situation: Situation,
        relaxed: frozenset[str],
        pins: dict[str, str] | None = None,
        named_staff: bool = True,
    ) -> None:
        """Without `named_staff`, only the number of free invigilators in each slot is
        checked. That is much faster, and never rules out a timetable that is valid.
        """
        self.uni, self.original = uni, original
        self.m = m = cp_model.CpModel()
        self.place: dict[tuple[str, str, str], cp_model.IntVar] = {}  # exam, slot, hall
        self.staff: dict[tuple[str, str, str], cp_model.IntVar] = {}  # exam, slot, person
        at: dict[tuple[str, str], cp_model.LinearExpr] = {}  # exam is in slot

        by_hall, by_person, duties = defaultdict(list), defaultdict(list), defaultdict(list)
        when = defaultdict(list)  # exam -> (slot index, exam is in slot)
        staff_needed = defaultdict(list)

        for e, exam in uni.exams.items():
            before = original[e] if original is not None else None
            sat = before is not None and uni.slots[before.slot].index < situation.now
            options = []
            for s, slot in uni.slots.items():
                if sat:
                    if s != before.slot:
                        continue
                else:
                    if slot.index < situation.now:
                        continue
                    if slot.day == "Sat" and NO_SATURDAY not in relaxed:
                        continue
                    if (pins and pins.get(e, s) != s) or (e, s) in situation.barred_slots:
                        continue
                    if slot.minutes and exam.minutes > slot.minutes:
                        continue
                    moved = before is not None and s != before.slot
                    if (
                        moved
                        and ONE_DAY_NOTICE not in relaxed
                        and slot.index < situation.now + NOTICE_SLOTS
                    ):
                        continue

                here = []
                for h, hall in uni.halls.items():
                    if sat:
                        allowed = h == before.hall
                    else:
                        allowed = (
                            hall.capacity >= len(exam.students)
                            and (hall.step_free or not exam.needs_step_free)
                            and (h, s) not in situation.closed_halls
                            and (e, h) not in situation.barred_halls
                        )
                    if allowed:
                        var = m.new_bool_var(f"{e}@{s}/{h}")
                        self.place[e, s, h] = var
                        by_hall[h, s].append((exam, var))
                        here.append(var)
                if not here:
                    continue
                at[e, s] = sum(here)
                when[e].append((slot.index, at[e, s]))
                options += here
                if not named_staff:
                    staff_needed[s].append(exam.invigilators_needed * at[e, s])
                    continue

                team = []
                for i in uni.invigilators:
                    if (i not in before.invigilators) if sat else ((i, s) in situation.away):
                        continue
                    var = m.new_bool_var(f"{e}@{s}:{i}")
                    self.staff[e, s, i] = var
                    team.append(var)
                    by_person[i, s].append(var)
                    duties[i].append(var)
                m.add(sum(team) == exam.invigilators_needed * at[e, s])
            m.add_exactly_one(options)  # no options at all makes the model infeasible

        for s, needed in staff_needed.items():
            m.add(sum(needed) <= sum((i, s) not in situation.away for i in uni.invigilators))
        for variables in by_person.values():
            m.add_at_most_one(variables)
        for (h, _), here in by_hall.items():
            if not uni.halls[h].shared:
                m.add_at_most_one(var for _, var in here)
                continue
            m.add(sum(len(exam.students) * var for exam, var in here) <= uni.halls[h].capacity)
            for exam, alone in here:
                if exam.alone:
                    for _, var in here:
                        if var is not alone:
                            m.add_implication(alone, var.negated())
        for link in uni.links:
            first, second = (sum(n * var for n, var in when[e]) for e in (link.first, link.second))
            if link.kind == AFTER:
                m.add(first >= second + 1)
            elif link.kind == APART:
                both = defaultdict(list)
                for n, var in when[link.first] + when[link.second]:
                    both[n].append(var)
                for variables in both.values():
                    m.add(sum(variables) <= 1)
            else:
                m.add(first == second)
        if DUTY_CAP not in relaxed:
            for i, variables in duties.items():
                m.add(sum(variables) <= uni.invigilators[i].max_duties)

        # Students taking identical exams give identical constraints, so add each once.
        exams_of = defaultdict(set)
        for e, exam in uni.exams.items():
            for student in exam.students:
                exams_of[student].add(e)
        slots_of_day = defaultdict(list)
        for s, slot in uni.slots.items():
            slots_of_day[slot.date].append(s)
        for combo in {frozenset(c) for c in exams_of.values()}:
            for day_slots in slots_of_day.values():
                day_terms = []
                for s in day_slots:
                    terms = [at[e, s] for e in combo if (e, s) in at]
                    if len(terms) > 1:
                        m.add(sum(terms) <= 1)
                    day_terms += terms
                if MAX_TWO_PER_DAY not in relaxed and len(day_terms) > MAX_EXAMS_PER_DAY:
                    m.add(sum(day_terms) <= MAX_EXAMS_PER_DAY)

        if original is not None:
            self._minimise_disruption(original)

    def _minimise_disruption(self, original: Timetable) -> None:
        """Strict priority: new times, then new halls, then staff changes. An earlier time
        counts EARLIER_PENALTY times as much as a later one. Times and halls are weighted
        by the number of students in each exam.
        """
        time_weight, hall_weight = _weights(self.uni)
        moves = []
        for (e, s, h), var in self.place.items():
            size = len(self.uni.exams[e].students)
            if s != original[e].slot:
                earlier = self.uni.slots[s].index < self.uni.slots[original[e].slot].index
                moves.append(time_weight * (EARLIER_PENALTY if earlier else 1) * size * var)
            elif h != original[e].hall:
                moves.append(hall_weight * size * var)
        self.disruption = sum(moves)  # times and halls only
        self.m.minimize(self.disruption + sum(
            var for (e, _, i), var in self.staff.items() if i not in original[e].invigilators))

    def solve(self, seconds: float, max_disruption: int | None = None) -> tuple[dict[str, Booking], bool, int] | None:
        """Return (timetable, proven best, cost), or None if proven impossible."""
        model = self.m
        if max_disruption is not None:
            model = model.clone()
            model.add(self.disruption <= max_disruption)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(seconds, 0.1)
        # One worker gives the same answer every time, and suits a small server.
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = 1
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE:
            return None
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise SolverTimeout(f"No answer in {seconds}s ({solver.status_name(status)})")
        team = defaultdict(set)
        for (e, _, i), var in self.staff.items():
            if solver.boolean_value(var):
                team[e].add(i)
        timetable = {
            e: Booking(s, h, frozenset(team[e]))
            for (e, s, h), var in self.place.items()
            if solver.boolean_value(var)
        }
        return timetable, status == cp_model.OPTIMAL, round(solver.objective_value)

    def require_real_alternative(self, plan: Plan) -> bool:
        """Make the next plan a real choice, not the same plan with a detail changed.

        The largest exam given a new time must go to a different time. If no times
        changed, the largest exam given a new hall must go to a different hall.
        Returns False if nothing moved, so there is no choice to offer.
        """
        largest = _largest_moved(self.uni, plan)
        if largest is None:
            return False
        booking = plan.timetable[largest]
        for (e, s, h), var in self.place.items():
            if e == largest and s == booking.slot and (plan.new_time or h == booking.hall):
                self.m.add(var == 0)
        return True


def _largest_moved(uni: University, plan: Plan) -> str | None:
    moved = plan.new_time or plan.new_hall
    return max(moved, key=lambda e: (len(uni.exams[e].students), e)) if moved else None


class _Repairer:
    """Finds the least disruptive timetable in two steps.

    1. Ignore who invigilates. The best timetable found this way sets a floor: no real
       timetable can disrupt students less.
    2. Solve the full problem without going above that floor. Nearly every move is ruled
       out at once, so this is quick. An answer here is therefore the true best.

    If staffing makes the floor unreachable, solve the full problem without it.
    """

    def __init__(self, uni: University, original: Timetable, situation: Situation, relaxed: frozenset[str]) -> None:
        self.outline = _Model(uni, original, situation, relaxed, named_staff=False)
        self.full = _Model(uni, original, situation, relaxed)

    def solve(self, seconds: float) -> tuple[dict[str, Booking], bool] | None:
        end = time.monotonic() + seconds
        try:
            outline = self.outline.solve(seconds / 2)
            if outline is None:
                return None
            _, floor_is_proven, floor = outline
            result = self.full.solve((end - time.monotonic()) / 2, max_disruption=floor)
        except SolverTimeout:
            result = None
        if result is None:  # not "impossible": only that the shortcut did not work
            result, floor_is_proven = self.full.solve(end - time.monotonic()), True
        if result is None:
            return None
        timetable, proven, _ = result
        return timetable, proven and floor_is_proven

    def require_real_alternative(self, plan: Plan) -> bool:
        return self.outline.require_real_alternative(plan) and self.full.require_real_alternative(plan)


class _BigRepairer:
    """The same two methods, for a university too big for the full model."""

    def __init__(self, uni: University, original: Timetable, situation: Situation, relaxed: frozenset[str]) -> None:
        time_weight, hall_weight = _weights(uni)
        index = {s: slot.index for s, slot in uni.slots.items()}
        # big.py counts halls that hold one exam each and knows no other rules; shared.py covers the rest.
        plain = not uni.links and not any(h.shared for h in uni.halls.values()) and not any(s.minutes for s in uni.slots.values())
        self.uni, self.steps = uni, (BigRepairer if plain else SharedRepairer)(
            uni, original, situation, relaxed,
            lambda old, new: time_weight * (EARLIER_PENALTY if index[new] < index[old] else 1), hall_weight)

    def solve(self, seconds: float) -> tuple[dict[str, Booking], bool] | None:
        try:
            return self.steps.solve(seconds)
        except TimeoutError as error:
            raise SolverTimeout(f"No answer in {seconds}s ({error})") from None

    def require_real_alternative(self, plan: Plan) -> bool:
        largest = _largest_moved(self.uni, plan)
        if largest is not None:
            self.steps.avoid(largest, plan.timetable[largest], any_hall=bool(plan.new_time))
        return largest is not None


def _is_big(uni: University) -> bool:
    return len(uni.exams) * len(uni.slots) * max(len(uni.invigilators), len(uni.halls)) > BIG


def _describe(uni: University, original: Timetable, timetable: dict[str, Booking], best: bool) -> Plan:
    new_time, new_hall, new_staff = [], [], []
    for e, booking in sorted(timetable.items()):
        before = original[e]
        if booking.slot != before.slot:
            new_time.append(e)
        elif booking.hall != before.hall:
            new_hall.append(e)
        elif booking.invigilators != before.invigilators:
            new_staff.append(e)
    time_students = set().union(*(uni.exams[e].students for e in new_time))
    earlier = [e for e in new_time if uni.slots[timetable[e].slot].index < uni.slots[original[e].slot].index]
    earlier_students = set().union(*(uni.exams[e].students for e in earlier))
    hall_students = set().union(*(uni.exams[e].students for e in new_hall)) - time_students
    return Plan(
        timetable, tuple(new_time), tuple(new_hall), tuple(new_staff),
        len(time_students), len(earlier_students), len(hall_students), best,
    )


def build_timetable(uni: University, pins: dict[str, str] | None = None, seconds: float = 30) -> dict[str, Booking]:
    """Create a first timetable from nothing. `pins` fixes exams to slots."""
    result = _Model(uni, None, Situation(), frozenset(), pins).solve(seconds)
    if result is None:
        raise ValueError("No valid timetable exists for this university")
    return result[0]


def repair(
    uni: University,
    original: Timetable,
    situation: Situation,
    relaxed: frozenset[str] = frozenset(),
    max_plans: int = 3,
    seconds: float = 20,
) -> list[Plan]:
    """Return up to `max_plans` repairs, best first. Empty means proven impossible.

    There may be fewer than `max_plans` if no further distinct choice exists.
    `seconds` limits each plan, not the whole call.
    """
    validate_inputs(uni, situation, relaxed)
    model = (_BigRepairer if _is_big(uni) else _Repairer)(uni, original, situation, relaxed)
    plans: list[Plan] = []
    while len(plans) < max_plans:
        try:
            result = model.solve(seconds)
        except SolverTimeout:
            if plans:
                break  # keep the plans we have
            raise
        if result is None:
            break
        plans.append(_describe(uni, original, *result))
        if not model.require_real_alternative(plans[-1]):
            break
    return plans


def explain(
    uni: University,
    original: Timetable,
    situation: Situation,
    relaxed: frozenset[str] = frozenset(),
    seconds: float = 20,
) -> Explanation:
    """Explain why no repair exists. Raises ValueError if one does."""
    validate_inputs(uni, situation, relaxed)

    def works(relax: frozenset[str]) -> bool:
        if _is_big(uni):
            return _BigRepairer(uni, original, situation, relax).solve(seconds) is not None
        model = _Model(uni, original, situation, relax)
        model.m.clear_objective()  # only asking whether any timetable exists
        return model.solve(seconds) is not None

    if works(relaxed):
        raise ValueError("A repair exists, so there is nothing to explain")
    if not works(FLEXIBLE_RULES):
        return Explanation(frozenset(), frozenset(), possible=False)

    # Drop each rule in turn. If it is still impossible without the rule, the rule
    # is not part of the conflict. What remains is a smallest-possible conflict:
    # removing any one rule from it would resolve it.
    conflict = FLEXIBLE_RULES - relaxed
    for rule in sorted(conflict):
        if not works(FLEXIBLE_RULES - (conflict - {rule})):
            conflict -= {rule}

    # Another conflict may exist too, so test each fix against the full rule set.
    fixes = frozenset(r for r in conflict if works(relaxed | {r}))
    return Explanation(conflict, fixes, possible=True)
