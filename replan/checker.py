"""Independent timetable checker.

Plain Python with no solver import: it re-derives every rule from the data, so a
modelling mistake in solver.py shows up here instead of being repeated.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .models import (
    AFTER,
    APART,
    DUTY_CAP,
    MAX_EXAMS_PER_DAY,
    MAX_TWO_PER_DAY,
    NO_SATURDAY,
    NOTICE_SLOTS,
    ONE_DAY_NOTICE,
    TOGETHER,
    Situation,
    Timetable,
    University,
    validate_inputs,
)


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str


def check(
    uni: University,
    timetable: Timetable,
    situation: Situation = Situation(),
    original: Timetable | None = None,
    relaxed: frozenset[str] = frozenset(),
) -> list[Violation]:
    """Return every broken rule. An empty list means the timetable is valid.

    `original` is the timetable before the repair. Without it, the rules about
    changes (notice, exams already sat) cannot be checked, so it is required
    once the exam period has started.
    """
    validate_inputs(uni, situation, relaxed)
    if original is None and situation.now > 0:
        raise ValueError("original is required once exams have started")

    found: list[Violation] = []

    def fail(rule: str, message: str) -> None:
        found.append(Violation(rule, message))

    for exam_id in uni.exams.keys() - timetable.keys():
        fail("missing_exam", f"{exam_id} is not scheduled")

    known = {}
    for exam_id, booking in timetable.items():
        bad = [exam_id] if exam_id not in uni.exams else []
        bad += [booking.slot] if booking.slot not in uni.slots else []
        bad += [booking.hall] if booking.hall not in uni.halls else []
        bad += [i for i in booking.invigilators if i not in uni.invigilators]
        if bad:
            fail("unknown_id", f"{exam_id} refers to unknown {', '.join(bad)}")
        else:
            known[exam_id] = booking

    in_hall = defaultdict(list)
    on_duty = defaultdict(list)
    student_slot = defaultdict(list)
    student_day = defaultdict(list)
    duties: Counter[str] = Counter()

    for exam_id, booking in known.items():
        exam, hall, slot = uni.exams[exam_id], uni.halls[booking.hall], uni.slots[booking.slot]
        already_sat = original is not None and slot.index < situation.now

        in_hall[hall.id, slot.id].append(exam_id)
        for person in booking.invigilators:
            on_duty[person, slot.id].append(exam_id)
            duties[person] += 1
        for student in exam.students:
            student_slot[student, slot.id].append(exam_id)
            student_day[student, slot.date].append(exam_id)

        if len(exam.students) > hall.capacity:
            fail("capacity", f"{exam_id} has {len(exam.students)} students; {hall.name} seats {hall.capacity}")
        if slot.minutes and exam.minutes > slot.minutes:
            fail("too_long", f"{exam_id} lasts {exam.minutes} minutes; {slot.id} is {slot.minutes}")
        if exam.needs_step_free and not hall.step_free:
            fail("step_free", f"{exam_id} needs step-free access; {hall.name} has none")
        if len(booking.invigilators) != exam.invigilators_needed:
            fail("staffing", f"{exam_id} needs {exam.invigilators_needed} invigilators, has {len(booking.invigilators)}")
        if not already_sat:
            if (hall.id, slot.id) in situation.closed_halls:
                fail("closed_hall", f"{exam_id} is in {hall.name} at {slot.id}, which is closed")
            if (exam_id, slot.id) in situation.barred_slots:
                fail("officer_limit", f"{exam_id} is at {slot.id}, which the officer ruled out")
            if (exam_id, hall.id) in situation.barred_halls:
                fail("officer_limit", f"{exam_id} is in {hall.name}, which the officer ruled out")
            for person in booking.invigilators:
                if (person, slot.id) in situation.away:
                    fail("invigilator_away", f"{person} is away at {slot.id} but assigned to {exam_id}")
        if slot.day == "Sat" and NO_SATURDAY not in relaxed:
            fail(NO_SATURDAY, f"{exam_id} is on Saturday")

        before = original.get(exam_id) if original is not None else None
        if before is not None:
            old_index = uni.slots[before.slot].index
            if old_index < situation.now and booking != before:
                fail("already_sat", f"{exam_id} has been sat and cannot change")
            elif booking.slot != before.slot:
                if slot.index < situation.now:
                    fail("in_the_past", f"{exam_id} was moved to {slot.id}, which has passed")
                elif slot.index < situation.now + NOTICE_SLOTS and ONE_DAY_NOTICE not in relaxed:
                    fail(ONE_DAY_NOTICE, f"{exam_id} was moved to {slot.id} with under a day's notice")

    for (hall_id, slot_id), exams in in_hall.items():
        if len(exams) < 2:
            continue
        hall = uni.halls[hall_id]
        if not hall.shared or any(uni.exams[e].alone for e in exams):
            fail("hall_clash", f"{hall_id} at {slot_id} holds {', '.join(sorted(exams))}")
        seated = sum(len(uni.exams[e].students) for e in exams)
        if hall.shared and seated > hall.capacity:
            fail("capacity", f"{hall_id} at {slot_id} seats {hall.capacity}; {', '.join(sorted(exams))} need {seated}")
    for (person, slot_id), exams in on_duty.items():
        if len(exams) > 1:
            fail("invigilator_clash", f"{person} at {slot_id} covers {', '.join(sorted(exams))}")
    for (student, slot_id), exams in student_slot.items():
        if len(exams) > 1:
            fail("student_clash", f"{student} at {slot_id} sits {', '.join(sorted(exams))}")
    for link in uni.links:
        if link.first not in known or link.second not in known:
            continue
        first, second = (uni.slots[known[e].slot].index for e in (link.first, link.second))
        if link.kind == AFTER and first <= second:
            fail("order", f"{link.first} must come after {link.second}")
        elif link.kind == TOGETHER and first != second:
            fail("together", f"{link.first} and {link.second} must be at the same time")
        elif link.kind == APART and first == second:
            fail("apart", f"{link.first} and {link.second} must not be at the same time")
    if MAX_TWO_PER_DAY not in relaxed:
        for (student, date), exams in student_day.items():
            if len(exams) > MAX_EXAMS_PER_DAY:
                fail(MAX_TWO_PER_DAY, f"{student} sits {len(exams)} exams on {date}")
    if DUTY_CAP not in relaxed:
        for person, count in duties.items():
            if count > uni.invigilators[person].max_duties:
                fail(DUTY_CAP, f"{person} has {count} duties, limit {uni.invigilators[person].max_duties}")

    return sorted(found, key=lambda v: (v.rule, v.message))
