"""A made-up university. Every person, hall and course here is fictional.

The people and courses are generated from a fixed seed. The starting timetable is
stored in data/sample_timetable.json so that it never changes between runs.
Rebuild it with:  python -m replan.sample
"""

from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

from .models import Booking, Exam, Hall, Invigilator, Slot, University

TIMETABLE_FILE = Path(__file__).parent / "data" / "sample_timetable.json"

COHORT_SIZE = 45
STUDENTS_PER_INVIGILATOR = 50
PROGRAMMES = {
    "CSC": "Computer Science",
    "EEE": "Electrical Engineering",
    "PHY": "Physics",
    "ECO": "Economics",
    "LAW": "Law",
    "BIO": "Biology",
}
MATHS_PROGRAMMES = ("CSC", "EEE", "PHY")
ELECTIVES = {"PHI": "Philosophy", "MUS": "Music", "GEO": "Geography"}
# Fixed so the demo always has a full-year exam on Friday morning.
PINS = {"GST101": "Wed-1", "GST201": "Fri-1"}


def load_university() -> University:
    rng = random.Random(2027)

    halls = [
        Hall("GREAT", "Great Hall", 300, True),
        Hall("SCI", "Science Theatre", 150, True),
        Hall("ANNEX", "Library Annex", 80, True),
        Hall("ROOM1", "Seminar Room 1", 60, False),
        Hall("ROOM2", "Seminar Room 2", 60, True),
    ]

    monday = date(2027, 6, 7)
    slots = []
    for d, day in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat")):
        for p, start in enumerate(("09:00", "12:30", "16:00")):
            iso = (monday + timedelta(days=d)).isoformat()
            slots.append(Slot(f"{day}-{p + 1}", len(slots), iso, day, start))

    names = (
        "A. Bello", "C. Duarte", "E. Fofana", "G. Haas", "I. Jimoh", "K. Lindqvist", "M. Nair",
        "O. Petrov", "Q. Reyes", "S. Tanaka", "U. Varga", "W. Xu", "Y. Zane", "B. Achebe",
    )
    invigilators = [Invigilator(f"INV{n:02}", name, 5) for n, name in enumerate(names, 1)]

    enrolled: dict[str, set[str]] = {}
    titles: dict[str, str] = {}

    def add(code: str, title: str, students: list[str]) -> None:
        titles[code] = title
        enrolled.setdefault(code, set()).update(students)

    number = 0
    for year in (1, 2):
        for prog, prog_name in PROGRAMMES.items():
            cohort = [f"S{number + n:04}" for n in range(1, COHORT_SIZE + 1)]
            number += COHORT_SIZE
            add(f"GST{year}01", f"General Studies {year}", cohort)
            add(f"{prog}{year}10", f"{prog_name} {year}A", cohort)
            add(f"{prog}{year}20", f"{prog_name} {year}B", cohort)
            if prog in MATHS_PROGRAMMES:
                add(f"MTH{year}01", f"Mathematics {year}", cohort)
            for student in rng.sample(cohort, 20):
                code = rng.choice(sorted(ELECTIVES))
                add(f"{code}{year}30", f"{ELECTIVES[code]} {year}", [student])

    step_free = {"LAW110", "BIO220", "GST101", "GST201"}
    exams = [
        Exam(
            code,
            titles[code],
            frozenset(students),
            math.ceil(len(students) / STUDENTS_PER_INVIGILATOR),
            code in step_free,
        )
        for code, students in sorted(enrolled.items())
    ]

    return University(
        "Harmattan University (fictional)",
        {h.id: h for h in halls},
        {s.id: s for s in slots},
        {i.id: i for i in invigilators},
        {e.id: e for e in exams},
    )


def load_timetable() -> dict[str, Booking]:
    raw = json.loads(TIMETABLE_FILE.read_text(encoding="utf-8"))
    return {e: Booking(b["slot"], b["hall"], frozenset(b["invigilators"])) for e, b in raw.items()}


def _rebuild() -> None:
    from .checker import check
    from .solver import build_timetable

    uni = load_university()
    timetable = build_timetable(uni, PINS)
    problems = check(uni, timetable)
    if problems:
        raise SystemExit(f"Refusing to save an invalid timetable: {problems[:5]}")
    raw = {
        e: {"slot": b.slot, "hall": b.hall, "invigilators": sorted(b.invigilators)}
        for e, b in sorted(timetable.items())
    }
    TIMETABLE_FILE.parent.mkdir(exist_ok=True)
    TIMETABLE_FILE.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {len(raw)} exams to {TIMETABLE_FILE}")


if __name__ == "__main__":
    _rebuild()
