"""Shared data types. No scheduling logic lives here.

The solver and the checker both use these types, but never each other's code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

# Flexible rules: a human may agree to relax these. Everything else is hard.
MAX_TWO_PER_DAY = "max_two_per_day"  # no student sits more than two exams a day
NO_SATURDAY = "no_saturday"  # Saturday is kept free
ONE_DAY_NOTICE = "one_day_notice"  # an exam moved to a new time gets a day's notice
DUTY_CAP = "duty_cap"  # no invigilator exceeds their agreed number of duties

FLEXIBLE_RULES = frozenset({MAX_TWO_PER_DAY, NO_SATURDAY, ONE_DAY_NOTICE, DUTY_CAP})

MAX_EXAMS_PER_DAY = 2
NOTICE_SLOTS = 3  # three slots make one day


@dataclass(frozen=True)
class Hall:
    id: str
    name: str
    capacity: int
    step_free: bool
    shared: bool = False  # several exams may sit here at once, up to its seats


@dataclass(frozen=True)
class Slot:
    id: str
    index: int  # position in the exam period, starting at 0
    date: str  # ISO date
    day: str  # Mon, Tue, ...
    start: str  # local start time
    minutes: int = 0  # how long it lasts; 0 if every exam fits


@dataclass(frozen=True)
class Invigilator:
    id: str
    name: str
    max_duties: int


@dataclass(frozen=True)
class Exam:
    id: str
    title: str
    students: frozenset[str]
    invigilators_needed: int
    needs_step_free: bool = False
    minutes: int = 0
    alone: bool = False  # must not share a hall, even a shared one


# Two exams that depend on each other
AFTER = "after"  # the first is sat at a later time than the second
TOGETHER = "together"  # both at the same time
APART = "apart"  # never at the same time


@dataclass(frozen=True)
class Link:
    kind: str
    first: str
    second: str


@dataclass(frozen=True)
class University:
    name: str
    halls: Mapping[str, Hall]
    slots: Mapping[str, Slot]
    invigilators: Mapping[str, Invigilator]
    exams: Mapping[str, Exam]
    links: tuple[Link, ...] = ()

    def dated(self) -> bool:
        """Longer than a week, so that "Thursday" alone could mean more than one date."""
        return len({s.date for s in self.slots.values()}) > len({s.day for s in self.slots.values()})


@dataclass(frozen=True)
class Booking:
    slot: str
    hall: str
    invigilators: frozenset[str]


# exam id -> booking
Timetable = Mapping[str, Booking]


@dataclass(frozen=True)
class Situation:
    """What has gone wrong, when we are asking, and what the officer has ruled out for this repair.

    Exams in slots before `now` have been sat and can never change.
    """

    closed_halls: frozenset[tuple[str, str]] = field(default_factory=frozenset)  # (hall, slot)
    away: frozenset[tuple[str, str]] = field(default_factory=frozenset)  # (invigilator, slot)
    now: int = 0
    barred_slots: frozenset[tuple[str, str]] = field(default_factory=frozenset)  # (exam, slot)
    barred_halls: frozenset[tuple[str, str]] = field(default_factory=frozenset)  # (exam, hall)


def validate_inputs(uni: University, situation: Situation, relaxed: frozenset[str]) -> None:
    """Reject unknown ids, so a typo can't silently mean 'nothing is wrong'."""
    unknown = [h for h, _ in situation.closed_halls if h not in uni.halls]
    unknown += [i for i, _ in situation.away if i not in uni.invigilators]
    unknown += [s for _, s in situation.closed_halls | situation.away | situation.barred_slots if s not in uni.slots]
    unknown += [e for e, _ in situation.barred_slots | situation.barred_halls if e not in uni.exams]
    unknown += [h for _, h in situation.barred_halls if h not in uni.halls]
    unknown += [r for r in relaxed if r not in FLEXIBLE_RULES]
    if unknown:
        raise ValueError(f"Unknown ids: {sorted(set(unknown))}")
    if not 0 <= situation.now <= len(uni.slots):
        raise ValueError(f"now must be between 0 and {len(uni.slots)}")
