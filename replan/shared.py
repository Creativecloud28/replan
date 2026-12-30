"""Repairs for a university whose exams share halls: only look closely at the exams a repair touches.

big.py counts halls, which only works while each holds one exam. Here halls hold as many exams as they
have seats for. A flood in one hall leaves most exams alone, so:

1. Only exams that must move get a full set of choices. Every other exam has one: stay as it is, or
   leave at the lowest price any move of it could cost. That model is small, and because leaving is
   never overpriced, its best answer can't cost more than the best real repair.
2. If the answer makes another exam leave, or breaks a rule that had been left out, that exam or rule
   is added in full and the model is solved again. Once nothing is missing, the answer is a real
   repair, and by step 1 no repair moves students less. That is a proof, not a guess.
3. A second, small solver names the invigilators, changing as few as it can. Exams that keep their
   time and lose nobody keep their whole team, unless there is no other way. Staff are not part of
   the proof.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict

from ortools.sat.python import cp_model

from .models import (
    AFTER, APART, DUTY_CAP, MAX_EXAMS_PER_DAY, MAX_TWO_PER_DAY, NO_SATURDAY, NOTICE_SLOTS, ONE_DAY_NOTICE,
    Booking, Situation, Timetable, University,
)

Place = tuple[str, str]  # slot, hall


def _solver(seconds: float) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(seconds, 0.1)
    solver.parameters.num_workers = 1  # the same answer every time
    solver.parameters.random_seed = 1
    return solver


class SharedRepairer:
    """`time_cost(old, new)` and `hall_cost`, per student, come from solver.py so both rank plans alike."""

    def __init__(self, uni: University, original: Timetable, situation: Situation, relaxed: frozenset[str],
                 time_cost, hall_cost: int) -> None:
        self.uni, self.original, self.situation, self.relaxed = uni, original, situation, relaxed
        self.time_cost, self.hall_cost = time_cost, hall_cost
        self.size = {e: len(x.students) for e, x in uni.exams.items()}
        self.index = {s: slot.index for s, slot in uni.slots.items()}
        self.date = {s: slot.date for s, slot in uni.slots.items()}
        self.sat = {e for e, b in original.items() if self.index[b.slot] < situation.now}
        self.banned: set[tuple[str, str, str]] = set()  # exam, slot, hall

        exams_of = defaultdict(set)
        for e, exam in uni.exams.items():
            for student in exam.students:
                exams_of[student].add(e)
        # Students with the same exams count once. Sorted, so that every run gives the same answer.
        self.combos = [frozenset(c) for c in sorted({tuple(sorted(c)) for c in exams_of.values() if len(c) > 1})]
        self.combos_of, self.clashes = defaultdict(list), defaultdict(set)
        for combo in self.combos:
            for e in combo:
                self.combos_of[e].append(combo)
                self.clashes[e] |= combo - {e}
        self.links_of = defaultdict(list)
        for link in uni.links:
            self.links_of[link.first].append(link)
            self.links_of[link.second].append(link)

        self.staff_free = {s: sum((i, s) not in situation.away for i in uni.invigilators) for s in uni.slots}
        duties = sum(x.invigilators_needed for x in uni.exams.values())
        self.too_many_duties = DUTY_CAP not in relaxed and duties > sum(i.max_duties for i in uni.invigilators.values())
        self.open: dict[str, dict[Place, int]] = {}  # exam looked at in full -> its choices and their costs
        self.days: set[tuple[frozenset[str], str]] = set()  # these exams on this date share a student
        for e, b in original.items():
            if e not in self.sat and (b.slot, b.hall) not in self._choices(e):
                self._look_at(e)

    # --- what an exam may do ---

    def _choices(self, e: str) -> dict[Place, int]:
        """Every allowed (slot, hall) with its cost, looking at this exam alone."""
        exam, before, now = self.uni.exams[e], self.original[e], self.situation.now
        halls = [h for h, hall in self.uni.halls.items()
                 if hall.capacity >= self.size[e] and (hall.step_free or not exam.needs_step_free)
                 and (e, h) not in self.situation.barred_halls]
        found = {}
        for s, slot in self.uni.slots.items():
            if (slot.index < now or (e, s) in self.situation.barred_slots or (slot.day == "Sat" and NO_SATURDAY not in self.relaxed)
                    or (slot.minutes and exam.minutes > slot.minutes)
                    or (s != before.slot and ONE_DAY_NOTICE not in self.relaxed and slot.index < now + NOTICE_SLOTS)):
                continue
            price = self.time_cost(before.slot, s) if s != before.slot else self.hall_cost
            for h in halls:
                if (h, s) not in self.situation.closed_halls and (e, s, h) not in self.banned:
                    found[s, h] = 0 if (s, h) == (before.slot, before.hall) else price * self.size[e]
        return found

    def _look_at(self, e: str) -> None:
        self.open[e] = self._choices(e)
        if MAX_TWO_PER_DAY not in self.relaxed:  # days that are already full for one of its students
            for combo in self.combos_of[e]:
                there = defaultdict(set)
                for x in combo - {e}:
                    there[self.date[self.original[x].slot]].add(x)
                for date, others in there.items():
                    if len(others) >= MAX_EXAMS_PER_DAY:
                        self.days.add((frozenset(others | {e}), date))

    # --- the small model ---

    def _build(self):
        uni, m, open_ = self.uni, cp_model.CpModel(), self.open
        cost, place, at = [], {}, {}
        stay = {e: m.new_bool_var(e) for e in uni.exams if e not in open_ and e not in self.sat}
        for e, var in stay.items():
            cheapest = self._cheapest(e)
            if cheapest is None:
                m.add(var == 1)
            else:
                cost.append(cheapest * (1 - var))
        seated, needed = defaultdict(list), defaultdict(list)
        for e, var in stay.items():
            b = self.original[e]
            seated[b.slot, b.hall].append((e, var))
            needed[b.slot].append(uni.exams[e].invigilators_needed * var)
        for e, choices in open_.items():
            by_slot = defaultdict(list)
            for (s, h), price in self._useful(e, choices, seated).items():
                var = place[e, s, h] = m.new_bool_var("")
                by_slot[s].append(var)
                cost.append(price * var)
            m.add_exactly_one(var for group in by_slot.values() for var in group)
            for s, group in by_slot.items():
                at[e, s] = m.new_bool_var("")
                m.add(sum(group) == at[e, s])
                needed[s].append(uni.exams[e].invigilators_needed * at[e, s])
        for (e, s, h), var in place.items():
            seated[s, h].append((e, var))
        for (s, h), here in seated.items():
            if len(here) < 2:
                continue
            if not uni.halls[h].shared:
                m.add_at_most_one(var for _, var in here)
                continue
            m.add(sum(self.size[e] * var for e, var in here) <= uni.halls[h].capacity)
            for e, var in here:
                if uni.exams[e].alone:
                    for x, other in here:
                        if x != e:
                            m.add_implication(var, other.negated())
        for s, load in needed.items():
            m.add(sum(load) <= self.staff_free[s])

        def here(e: str, s: str):
            """Is this exam in this slot? None if it can't be, or if that is not known yet."""
            if e in open_:
                return at.get((e, s))
            return (1 if e in self.sat else stay[e]) if self.original[e].slot == s else None

        for e in open_:
            for x in sorted(self.clashes[e]):
                if x in open_ and x < e:
                    continue
                for s in ([self.original[x].slot] if x not in open_ else uni.slots):
                    if (e, s) in at and here(x, s) is not None:
                        m.add(at[e, s] + here(x, s) <= 1)
            for link in self.links_of[e]:
                self._link(m, link, e, at, here)
        for group, date in sorted((sorted(group), date) for group, date in self.days):
            load = [v for e in group for s in uni.slots if self.date[s] == date and (v := here(e, s)) is not None]
            if len(load) > MAX_EXAMS_PER_DAY:
                m.add(sum(load) <= MAX_EXAMS_PER_DAY)
        m.minimize(sum(cost))
        return m, stay, place

    def _cheapest(self, e: str) -> int | None:
        """The least any move of this exam could cost. None if it has nowhere else to go."""
        if e not in self._floor:
            b = self.original[e]
            self._floor[e] = min((c for p, c in self._choices(e).items() if p != (b.slot, b.hall)), default=None)
        return self._floor[e]

    @property
    def _floor(self) -> dict[str, int | None]:
        return self.__dict__.setdefault("_floors", {})

    def _useful(self, e: str, choices: dict[Place, int], seated) -> dict[Place, int]:
        """Leave out empty halls that can't matter. With n exams on the move, one of the n smallest empty
        halls that fit is always free, and swapping into it costs nothing."""
        before, spare, found = self.original[e], defaultdict(list), {}
        for (s, h), price in choices.items():
            if (s, h) == (before.slot, before.hall) or (s, h) in seated:
                found[s, h] = price
            else:
                spare[s].append((self.uni.halls[h].capacity, h, price))
        for s, halls in spare.items():
            for _, h, price in sorted(halls)[:len(self.open)]:
                found[s, h] = price
        return found

    def _link(self, m, link, e: str, at, here) -> None:
        other = link.second if e == link.first else link.first
        for s in self.uni.slots:
            if (e, s) not in at:
                continue
            for t in ([self.original[other].slot] if other not in self.open else self.uni.slots):
                there = here(other, t)
                if there is None:
                    continue
                first, second = (s, t) if e == link.first else (t, s)
                wrong = (self.index[first] <= self.index[second] if link.kind == AFTER
                         else (s == t) if link.kind == APART else (s != t))
                if wrong:
                    m.add(at[e, s] + there <= 1)

    # --- the three steps ---

    def solve(self, seconds: float) -> tuple[dict[str, Booking], bool] | None:
        """Return (timetable, proven best), or None if proven impossible."""
        end = time.monotonic() + seconds
        if self.too_many_duties or self._too_few_seats():
            return None
        while True:
            m, stay, place = self._build()
            # Don't spend everything on one round: a good answer is enough to see which exams are still missing.
            for share in (4, 1):
                solver = _solver((end - time.monotonic()) / share)
                status = solver.solve(m)
                if status != cp_model.UNKNOWN:
                    break
            if status == cp_model.INFEASIBLE:
                return None
            if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                raise TimeoutError("No times found")
            leaving = [e for e, var in stay.items() if not solver.boolean_value(var)]
            if leaving:
                for e in leaving:
                    self._look_at(e)
                continue
            where = {e: (b.slot, b.hall) for e, b in self.original.items()}
            where |= {e: (s, h) for (e, s, h), var in place.items() if solver.boolean_value(var)}
            if self._add_missing_rules(where):
                continue
            return self._who(where, end - time.monotonic()), status == cp_model.OPTIMAL

    def _too_few_seats(self) -> bool:
        """A quick proof of "impossible": the exams with n students or more don't fit in all the halls that big, added up."""
        size, hall = sorted((self.size[e] for e in self.uni.exams if e not in self.sat), reverse=True), self.uni.halls
        room = sorted((hall[h].capacity for s, slot in self.uni.slots.items() for h in hall
                       if slot.index >= self.situation.now and hall[h].shared and (h, s) not in self.situation.closed_halls
                       and (slot.day != "Sat" or NO_SATURDAY in self.relaxed)), reverse=True)
        if not all(h.shared for h in hall.values()):
            return False
        seats = needed = used = 0
        for n, k in enumerate(size):
            needed += k
            while used < len(room) and room[used] >= k:
                seats += room[used]
                used += 1
            if needed > seats and (n + 1 == len(size) or size[n + 1] < k):
                return True
        return False

    def _add_missing_rules(self, where: dict[str, Place]) -> bool:
        """Look for student rules the small model did not know about. True if there were any."""
        sizes = len(self.days), len(self.open)
        for combo in self.combos:
            slots, dates = defaultdict(set), defaultdict(set)
            for e in combo:
                slots[where[e][0]].add(e)
                dates[self.date[where[e][0]]].add(e)
            broken = [group for group in slots.values() if len(group) > 1]
            if MAX_TWO_PER_DAY not in self.relaxed:
                for date, group in dates.items():
                    if len(group) > MAX_EXAMS_PER_DAY:
                        self.days.add((frozenset(group), date))
                        broken.append(group)
            self._open_if_all_closed(broken)
        for link in self.uni.links:
            first, second = (self.index[where[e][0]] for e in (link.first, link.second))
            if (first <= second if link.kind == AFTER else first == second if link.kind == APART else first != second):
                self._open_if_all_closed([{link.first, link.second}])
        return (len(self.days), len(self.open)) != sizes

    def _open_if_all_closed(self, groups) -> None:
        """A rule the starting timetable already breaks: nobody in it is on the move, so look at them all."""
        for group in groups:
            if not any(e in self.open for e in group):
                for e in sorted(group - self.sat):
                    self._look_at(e)

    def _who(self, where: dict[str, Place], seconds: float) -> dict[str, Booking]:
        end = time.monotonic() + seconds
        times = {e: s for e, (s, _) in where.items()}
        settled = {e for e, s in times.items() if e in self.sat or (
            s == self.original[e].slot and not any((i, s) in self.situation.away for i in self.original[e].invigilators))}
        for keep in (settled, self.sat):
            teams = self._teams(times, keep, end - time.monotonic())
            if teams:
                return {e: Booking(s, h, teams[e]) for e, (s, h) in where.items()}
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
        self.banned |= {(e, booking.slot, h) for h in (self.uni.halls if any_hall else [booking.hall])}
        self._look_at(e)
