"""A whole exam week as one spreadsheet file (CSV), to download, edit and load back.

Four parts, each under its own heading: WEEK, HALLS, INVIGILATORS and EXAMS. `write` makes one and
`read` checks one. Nothing in the file is trusted: every name, number and reference is checked, and
the timetable must pass checker.py before it can be used.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, timedelta

from .checker import check
from .models import FLEXIBLE_RULES, Booking, Exam, Hall, Invigilator, Slot, Timetable, University

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
HEADINGS = {
    "HALLS": ["Hall", "Seats", "Step-free", "Shared"],  # shared: several exams at once, up to its seats
    "INVIGILATORS": ["Name", "Most duties"],
    "EXAMS": ["Code", "Title", "Day", "Start", "Hall", "Needs step-free", "Invigilators", "Students"],
}
# Enough for a faculty, and small enough for a shared server and for an AI prompt.
MOST = {"HALLS": 20, "INVIGILATORS": 80, "EXAMS": 150}
MOST_STUDENTS = 5_000
MOST_CHARACTERS = 1_500_000


class BadTable(ValueError):
    """Says what to fix, in words that can be shown to the person who sent the file."""


def write(uni: University, timetable: Timetable) -> str:
    out = io.StringIO()
    row = csv.writer(out, lineterminator="\r\n").writerow
    yes = lambda value: "yes" if value else "no"
    slots = list(uni.slots.values())
    row(["WEEK"])
    row(["Monday", slots[0].date])
    row(["Start times", *(s.start for s in slots[:3])])
    row([])
    row(["HALLS"])
    row(HEADINGS["HALLS"])
    for hall in uni.halls.values():
        row([hall.name, hall.capacity, yes(hall.step_free), yes(hall.shared)])
    row([])
    row(["INVIGILATORS"])
    row(HEADINGS["INVIGILATORS"])
    for person in uni.invigilators.values():
        row([person.name, person.max_duties])
    row([])
    row(["EXAMS"])
    row(HEADINGS["EXAMS"])
    for e, booking in sorted(timetable.items(), key=lambda item: (uni.slots[item[1].slot].index, item[0])):
        exam, slot = uni.exams[e], uni.slots[booking.slot]
        row([e, exam.title, slot.day, slot.start, uni.halls[booking.hall].name, yes(exam.needs_step_free),
             "; ".join(uni.invigilators[i].name for i in sorted(booking.invigilators)), " ".join(sorted(exam.students))])
    return out.getvalue()


def listing(uni: University, timetable: Timetable) -> str:
    """Only where and when each exam is, one row each. For a session with more in it than this file's layout can hold."""
    out = io.StringIO()
    row = csv.writer(out, lineterminator="\r\n").writerow
    row(["Exam", "Date", "Day", "Start", "Hall", "Students", "Seats in the hall"])
    for e, booking in sorted(timetable.items(), key=lambda item: (uni.slots[item[1].slot].index, len(item[0]), item[0])):
        slot, hall = uni.slots[booking.slot], uni.halls[booking.hall]
        row([uni.exams[e].title, slot.date, slot.day, slot.start, hall.name, len(uni.exams[e].students), hall.capacity])
    return out.getvalue()


def _name(text: str, what: str, longest: int = 40) -> str:
    text = " ".join(text.split())
    # A name can't start with =, +, - or @, which a spreadsheet would run as a formula.
    if not re.fullmatch(r"\w[\w .,'’&()/-]*", text) or len(text) > longest:
        raise BadTable(f"{what}: “{text[:40]}” isn't a name it can use. Use up to {longest} letters, numbers and spaces.")
    return text


def _number(text: str, what: str, most: int) -> int:
    if not re.fullmatch(r"\d{1,6}", text.strip()) or not 1 <= int(text) <= most:
        raise BadTable(f"{what}: “{text[:20]}” should be a whole number from 1 to {most}.")
    return int(text)


def _yes(text: str, what: str) -> bool:
    if text.strip().lower() not in ("yes", "no", "y", "n", "true", "false", ""):
        raise BadTable(f"{what}: “{text[:20]}” should be yes or no.")
    return text.strip().lower() in ("yes", "y", "true")


def _parts(text: str) -> dict[str, list[tuple[int, list[str]]]]:
    if len(text) > MOST_CHARACTERS:
        raise BadTable("That file is too big. The limit is 1.5 MB.")
    if "\x00" in text:
        raise BadTable("That isn't a CSV file. In a spreadsheet program, save it as CSV.")
    parts: dict[str, list[tuple[int, list[str]]]] = {}
    here = None
    try:
        for n, cells in enumerate(csv.reader(io.StringIO(text.lstrip("\ufeff"))), 1):
            cells = [c.strip() for c in cells]
            while cells and not cells[-1]:
                cells.pop()
            if not cells:
                continue
            if len(cells) == 1 and cells[0].upper() in ("WEEK", *HEADINGS):
                here = parts.setdefault(cells[0].upper(), [])
            elif here is None:
                raise BadTable("That file has no WEEK heading at the top. Download the current timetable to see the layout.")
            else:
                here.append((n, cells))
    except csv.Error:
        raise BadTable("That isn't a CSV file. In a spreadsheet program, save it as CSV.") from None
    for part in ("WEEK", *HEADINGS):
        if not parts.get(part):
            raise BadTable(f"The {part} part is missing. Download the current timetable to see the layout.")
    for part, titles in HEADINGS.items():
        n, first = parts[part].pop(0)
        if [c.lower() for c in first] not in ([t.lower() for t in titles], [t.lower() for t in titles if t != "Shared"]):  # files from before halls could be shared
            raise BadTable(f"Line {n}: the columns under {part} should be {', '.join(titles)}.")
        if not parts[part]:
            raise BadTable(f"There is nothing under {part}.")
        if len(parts[part]) > MOST[part]:
            raise BadTable(f"There are {len(parts[part])} rows under {part}. The limit here is {MOST[part]}.")
    return parts


def _slots(rows: list[tuple[int, list[str]]]) -> dict[str, Slot]:
    said = {cells[0].lower(): cells[1:] for _, cells in rows}
    try:
        monday = date.fromisoformat(said["monday"][0])
    except (KeyError, IndexError, ValueError):
        raise BadTable("WEEK needs a line like: Monday,2027-06-07") from None
    if monday.weekday() != 0:
        raise BadTable(f"{monday} is a {monday:%A}, not a Monday.")
    starts = [re.sub(r"^(\d):", r"0\1:", s) for s in said.get("start times", [])]
    if len(starts) != 3 or starts != sorted(set(starts)) or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s) for s in starts):
        raise BadTable("WEEK needs three start times in order, like: Start times,09:00,12:30,16:00")
    return {f"{day}-{p + 1}": Slot(f"{day}-{p + 1}", d * 3 + p, (monday + timedelta(days=d)).isoformat(), day, start)
            for d, day in enumerate(DAYS) for p, start in enumerate(starts)}


def read(text: str) -> tuple[University, dict[str, Booking], frozenset[str]]:
    """Return the university, its timetable, and the flexible rules that timetable already breaks."""
    parts = _parts(text)
    slots = _slots(parts["WEEK"])
    at = {(s.day.lower(), s.start): s.id for s in slots.values()}

    def cells(part: str):
        width = len(HEADINGS[part])
        for n, row in parts[part]:
            yield f"Line {n}", (row + [""] * width)[:width]

    halls: dict[str, Hall] = {}
    hall_named: dict[str, str] = {}
    for line, (name, seats, step_free, shared) in cells("HALLS"):
        name = _name(name, line)
        if name.lower() in hall_named:
            raise BadTable(f"{line}: {name} is listed twice.")
        hall_named[name.lower()] = key = f"HALL{len(halls) + 1:02}"
        halls[key] = Hall(key, name, _number(seats, f"{line}, seats", 5_000), _yes(step_free, f"{line}, step-free"),
                          shared=_yes(shared, f"{line}, shared"))

    people: dict[str, Invigilator] = {}
    person_named: dict[str, str] = {}
    for line, (name, most) in cells("INVIGILATORS"):
        name = _name(name, line)
        if name.lower() in person_named:
            raise BadTable(f"{line}: {name} is listed twice. Add an initial to tell them apart.")
        person_named[name.lower()] = key = f"INV{len(people) + 1:02}"
        people[key] = Invigilator(key, name, _number(most, f"{line}, most duties", 18))

    exams: dict[str, Exam] = {}
    timetable: dict[str, Booking] = {}
    everyone: set[str] = set()
    for line, (code, title, day, start, hall, step_free, staff, students) in cells("EXAMS"):
        if not re.fullmatch(r"[A-Za-z0-9]{1,10}", code):
            raise BadTable(f"{line}: “{code[:20]}” isn't a code it can use. Use up to 10 letters and numbers, no spaces.")
        code = code.upper()
        if code in exams:
            raise BadTable(f"{line}: {code} is listed twice.")
        slot = at.get((day[:3].lower(), re.sub(r"^(\d):", r"0\1:", start)))
        if not slot:
            raise BadTable(f"{line}: {code} is on “{day[:12]} {start[:8]}”, which isn't one of this week's times.")
        if hall.lower() not in hall_named:
            raise BadTable(f"{line}: {code} is in “{hall[:40]}”, which isn't under HALLS.")
        team = [" ".join(p.split()) for p in staff.split(";") if p.strip()]
        for person in team:
            if person.lower() not in person_named:
                raise BadTable(f"{line}: “{person[:40]}” isn't under INVIGILATORS. Separate names with a semicolon.")
        if not team:
            raise BadTable(f"{line}: {code} has no invigilators.")
        sitting = frozenset(students.split())
        if not sitting:
            raise BadTable(f"{line}: {code} has no students. List their numbers with spaces between.")
        if any(len(s) > 20 for s in sitting):
            raise BadTable(f"{line}: a student number is longer than 20 characters. Separate them with spaces.")
        everyone |= sitting
        exams[code] = Exam(code, _name(title or code, line, 60), sitting, len({p.lower() for p in team}), _yes(step_free, f"{line}, needs step-free"))
        timetable[code] = Booking(slot, hall_named[hall.lower()], frozenset(person_named[p.lower()] for p in team))
    if len(everyone) > MOST_STUDENTS:
        raise BadTable(f"There are {len(everyone):,} students. The limit here is {MOST_STUDENTS:,}.")

    uni = University("Your timetable", halls, slots, people, exams)
    broken = check(uni, timetable)
    bent = frozenset(v.rule for v in broken) & FLEXIBLE_RULES
    hard = [v for v in broken if v.rule not in FLEXIBLE_RULES]
    if hard:
        more = f" And {len(hard) - 3} more." if len(hard) > 3 else ""
        said = "; ".join(_plain(v.message, uni) for v in hard[:3])
        raise BadTable(f"This timetable already has clashes, so there is nothing safe to start from. {said}.{more}")
    return uni, timetable, bent


def _plain(message: str, uni: University) -> str:
    """The checker speaks in ids. Put back the names from the file."""
    names = {h.id: h.name for h in uni.halls.values()} | {i.id: i.name for i in uni.invigilators.values()}
    names |= {s.id: f"{s.day} {s.start}" for s in uni.slots.values()}
    return re.sub(r"HALL\d\d|INV\d\d|\w{3}-\d", lambda m: names.get(m[0], m[0]), message)
