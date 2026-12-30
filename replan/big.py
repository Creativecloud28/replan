"""Repairs for a big university, one question at a time: when, then where, then who.

solver.py asks all three at once, which is exact but slows down quickly: at twice the size of the
sample it takes several seconds, and at four times it runs out of time. Here:

1. When. A solver picks the time of every exam. Halls are only counted, not named: for each group
   of halls, no more exams may need that group than it has halls (Hall's marriage theorem).
2. Where. A matching names a hall for every exam. If one slot can't be matched, that set of exams
   is ruled out for that slot and step 1 runs again.
3. Who. A second, small solver names the invigilators, changing as few as it can. Exams that keep
   their time and lose nobody keep their whole team, unless there is no other way.

Step 1 leaves nothing out that would make a repair cheaper for students, so once step 2 succeeds
its cost is the true lowest one for exam times and halls. Staff come last and are not part of that proof.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict

from ortools.sat.python import cp_model

from .models import (
    DUTY_CAP, MAX_EXAMS_PER_DAY, MAX_TWO_PER_DAY, NO_SATURDAY, NOTICE_SLOTS, ONE_DAY_NOTICE,
    Booking, Situation, Timetable, University,
)


def _solver(seconds: float) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(seconds, 0.1)
    solver.parameters.num_workers = 1  # the same answer every time
    solver.parameters.random_seed = 1
    return solver


class BigRepairer:
    """`time_cost(old, new)` and `hall_cost`, per student, come from solver.py so both rank plans alike."""

    def __init__(self, uni: University, original: Timetable, situation: Situation, relaxed: frozenset[str],
                 time_cost, hall_cost: int) -> None:
        self.uni, self.original, self.situation, self.relaxed = uni, original, situation, relaxed
        self.sat = {e for e, b in original.items() if uni.slots[b.slot].index < situation.now}
        self.banned: set[tuple[str, str, str]] = set()  # exam, slot, hall
        self.m = m = cp_model.CpModel()
        self.at: dict[tuple[str, str], cp_model.IntVar] = {}  # exam is in slot
        self.keeps: dict[str, cp_model.IntVar] = {}  # exam keeps its time and its hall
        cost = []
        for e, exam in uni.exams.items():
            before = original[e]
            for s in self._times(e):
                var = self.at[e, s] = m.new_bool_var(f"{e}@{s}")
                if s != before.slot:
                    cost.append(time_cost(before.slot, s) * len(exam.students) * var)
                elif e not in self.sat:
                    moves_hall = var
                    if before.hall in self._rooms(e, s):
                        self.keeps[e] = keep = m.new_bool_var(f"{e} stays")
                        m.add_implication(keep, var)
                        moves_hall = var - keep
                    cost.append(hall_cost * len(exam.students) * moves_hall)
            m.add_exactly_one(self.at[e, s] for s in self._times(e))
        m.minimize(sum(cost))
        self._one_exam_at_a_time()
        for s, slot in uni.slots.items():
            if slot.index < situation.now:
                continue
            self._count_halls(s)
            m.add(sum(x.invigilators_needed * self.at[e, s] for e, x in uni.exams.items() if (e, s) in self.at)
                  <= sum((i, s) not in situation.away for i in uni.invigilators))
        duties = sum(x.invigilators_needed for x in uni.exams.values())
        if DUTY_CAP not in relaxed and duties > sum(i.max_duties for i in uni.invigilators.values()):
            m.add_bool_or([])  # more duties than anyone has agreed to

    # --- the model ---

    def _rooms(self, e: str, s: str) -> list[str]:
        exam = self.uni.exams[e]
        return [h for h, hall in self.uni.halls.items()
                if hall.capacity >= len(exam.students) and (hall.step_free or not exam.needs_step_free)
                and (h, s) not in self.situation.closed_halls and (e, h) not in self.situation.barred_halls
                and (e, s, h) not in self.banned]

    def _times(self, e: str) -> list[str]:
        before, now = self.original[e].slot, self.situation.now
        if e in self.sat:
            return [before]
        return [s for s, slot in self.uni.slots.items()
                if slot.index >= now and (e, s) not in self.situation.barred_slots
                and (slot.day != "Sat" or NO_SATURDAY in self.relaxed)
                and (s == before or ONE_DAY_NOTICE in self.relaxed or slot.index >= now + NOTICE_SLOTS)
                and self._rooms(e, s)]

    def _one_exam_at_a_time(self) -> None:
        exams_of, days = defaultdict(set), defaultdict(list)
        for e, exam in self.uni.exams.items():
            for student in exam.students:
                exams_of[student].add(e)
        for s, slot in self.uni.slots.items():
            days[slot.date].append(s)
        for combo in {frozenset(c) for c in exams_of.values()}:  # students with the same exams count once
            for slots in days.values():
                day = []
                for s in slots:
                    here = [self.at[e, s] for e in combo if (e, s) in self.at]
                    if len(here) > 1:
                        self.m.add_at_most_one(here)
                    day += here
                if MAX_TWO_PER_DAY not in self.relaxed and len(day) > MAX_EXAMS_PER_DAY:
                    self.m.add(sum(day) <= MAX_EXAMS_PER_DAY)

    def _count_halls(self, s: str) -> None:
        """The groups are: step-free halls with `a` seats or more, plus any hall with `b` seats or more."""
        uni = self.uni
        halls = [h for h in uni.halls.values() if (h.id, s) not in self.situation.closed_halls]
        sizes = sorted({h.capacity for h in halls})
        here = [(e, next(c for c in sizes if c >= len(uni.exams[e].students)))
                for e in uni.exams if (e, s) in self.at and e not in self.sat]
        for b in [*sizes, None]:
            for a in [c for c in sizes if b is None or c <= b]:
                group = {h.id for h in halls if (h.step_free and h.capacity >= a) or (b and h.capacity >= b)}
                load = []
                for e, seats in here:
                    if (uni.exams[e].needs_step_free and seats >= a) or (b and seats >= b):
                        load.append(self.at[e, s])  # any hall it could have is in the group
                    elif e in self.keeps and self.original[e].slot == s and self.original[e].hall in group:
                        load.append(self.keeps[e])
                if len(load) > len(group):
                    self.m.add(sum(load) <= len(group))

    # --- the three steps ---

    def solve(self, seconds: float) -> tuple[dict[str, Booking], bool] | None:
        """Return (timetable, proven best), or None if proven impossible."""
        end = time.monotonic() + seconds
        while True:
            found = self._when(end - time.monotonic())
            if found is None:
                return None
            times, keeps, proven = found
            halls = self._where(times, keeps)
            if halls is not None:
                return self._who(times, halls, end - time.monotonic()), proven

    def _when(self, seconds: float) -> tuple[dict[str, str], set[str], bool] | None:
        solver = _solver(seconds)
        status = solver.solve(self.m)
        if status == cp_model.INFEASIBLE:
            return None
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise TimeoutError("No times found")
        return ({e: s for (e, s), var in self.at.items() if solver.boolean_value(var)},
                {e for e, var in self.keeps.items() if solver.boolean_value(var)}, status == cp_model.OPTIMAL)

    def _where(self, times: dict[str, str], keeps: set[str]) -> dict[str, str] | None:
        """The smallest hall that fits, by augmenting paths. None after ruling out a slot that has no matching."""
        placed = {e: self.original[e].hall for e in keeps | self.sat}
        by_slot = defaultdict(list)
        for e, s in times.items():
            by_slot[s].append(e)
        for s, exams in by_slot.items():
            holds = {placed[e]: e for e in exams if e in placed}
            fixed = set(holds)

            def seat(e: str, seen: set[str]) -> bool:
                rooms = [h for h in self._rooms(e, s) if h not in fixed and h not in seen]
                for h in sorted(rooms, key=lambda h: (self.uni.halls[h].capacity, self.uni.halls[h].step_free, h)):
                    if h in seen:
                        continue
                    seen.add(h)
                    if h not in holds or seat(holds[h], seen):
                        holds[h] = e
                        return True
                return False

            for e in sorted((e for e in exams if e not in placed), key=lambda e: (-len(self.uni.exams[e].students), e)):
                if not seat(e, set()):
                    kept = [self.keeps[x] for x in exams if x in keeps]
                    self.m.add(sum(self.at[x, s] for x in exams) + sum(kept) <= len(exams) + len(kept) - 1)
                    return None
            placed.update({e: h for h, e in holds.items()})
        return placed

    def _who(self, times: dict[str, str], halls: dict[str, str], seconds: float) -> dict[str, Booking]:
        end = time.monotonic() + seconds
        settled = {e for e, s in times.items() if e in self.sat or (
            s == self.original[e].slot and not any((i, s) in self.situation.away for i in self.original[e].invigilators))}
        for keep in (settled, self.sat):
            teams = self._teams(times, keep, end - time.monotonic())
            if teams:
                return {e: Booking(s, halls[e], teams[e]) for e, s in times.items()}
        # These times can't be staffed. Others might be, so this is not "impossible".
        raise TimeoutError("No staffing found")

    def _teams(self, times: dict[str, str], keep: set[str], seconds: float) -> dict[str, frozenset[str]] | None:
        """Everyone's duties, leaving the exams in `keep` exactly as they were."""
        uni, m = self.uni, cp_model.CpModel()
        teams = {e: self.original[e].invigilators for e in keep}
        busy = {(i, times[e]) for e in keep for i in teams[e]} | self.situation.away
        duties = Counter(i for team in teams.values() for i in team)
        on, at_once, more, changes = {}, defaultdict(list), defaultdict(list), []
        for e, s in times.items():
            if e in keep:
                continue
            free = [i for i in uni.invigilators if (i, s) not in busy]
            for i in free:
                var = on[e, i] = m.new_bool_var("")
                at_once[i, s].append(var)
                more[i].append(var)
                if i not in self.original[e].invigilators:
                    changes.append(var)
            m.add(sum(on[e, i] for i in free) == uni.exams[e].invigilators_needed)
        for group in at_once.values():
            m.add_at_most_one(group)
        if DUTY_CAP not in self.relaxed:
            for i, group in more.items():
                m.add(sum(group) <= uni.invigilators[i].max_duties - duties[i])
        m.minimize(sum(changes))
        solver = _solver(seconds)
        if solver.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None
        found = defaultdict(set)
        for (e, i), var in on.items():
            if solver.boolean_value(var):
                found[e].add(i)
        return teams | {e: frozenset(found[e]) for e in times if e not in keep}

    # --- the next option ---

    def avoid(self, e: str, booking: Booking, any_hall: bool) -> None:
        """Rule out this exam's new time, or with `any_hall` False only its new hall at that time."""
        self.banned.add((e, booking.slot, booking.hall))
        if any_hall or not self._rooms(e, booking.slot):
            self.m.add(self.at[e, booking.slot] == 0)
