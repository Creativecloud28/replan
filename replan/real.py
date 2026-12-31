"""A real exam session, packed into this repository: 16,365 students, 934 exams, 48 halls, two weeks.

It is `exam_comp_set3` from the examination track of the 2007 International Timetabling Competition: real
enrolments, rooms and exam times, without names. Halls hold several exams at once, exams have lengths, and
some must come after, with or apart from others. data/real-session-LICENSE.txt says where it comes from.

The file holds the problem, not the timetable that was used, so `evals/real.py` made a valid one and packed
both. It names no invigilators, and Saturday is a normal exam day in it, so that rule starts out relaxed.
"""

from __future__ import annotations

import gzip
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from .models import NO_SATURDAY, Booking, Exam, Hall, Link, Slot, University

FILE = Path(__file__).parent / "data" / "real-session.json.gz"
NAME = "A real exam session"


@lru_cache(maxsize=1)  # shared by every visitor, and never changed
def load_real() -> tuple[University, dict[str, Booking], frozenset[str]]:
    """Return the university, its timetable, and the flexible rule that timetable already breaks."""
    raw = json.loads(gzip.decompress(FILE.read_bytes()))
    halls = {f"R{n}": Hall(f"R{n}", f"Room {n}", seats, True, shared=True) for n, seats in enumerate(raw["halls"])}
    slots: dict[str, Slot] = {}
    for n, (day, start, minutes) in enumerate(raw["slots"]):
        when = date.fromisoformat(day)
        name = f"{when:%a}{when.day}"  # two weeks, so a weekday alone isn't enough
        key = f"{name}-{1 + sum(s.date == day for s in slots.values())}"
        slots[key] = Slot(key, n, day, f"{when:%a}", start, minutes)
    exams = {f"E{n}": Exam(f"E{n}", f"Exam {n}", frozenset(map(str, students)), 0, minutes=minutes, alone=bool(alone))
             for n, (minutes, alone, students) in enumerate(raw["exams"])}
    links = tuple(Link(kind, f"E{a}", f"E{b}") for kind, a, b in raw["links"])
    keys = list(slots)
    timetable = {f"E{n}": Booking(keys[slot], f"R{hall}", frozenset()) for n, (slot, hall) in enumerate(raw["timetable"])}
    return University(NAME, halls, slots, {}, exams, links), timetable, frozenset({NO_SATURDAY})
