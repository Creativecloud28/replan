"""Repairs on real exam sessions:  python -m evals.real <folder with the .exam files>
                                python -m evals.real <folder> --pack    the one the website offers

The data is the examination track of the 2007 International Timetabling Competition, which its authors
describe as real-world instances: enrolments, rooms and exam times from real exam sessions, without
names. Some files list the same rooms, so eight sessions does not mean eight universities. The one with
the most students, exam_comp_set3, is packed into this repository for the website (replan/real.py). Get
all eight, exam_comp_set1.exam to exam_comp_set8.exam, from the Apache-licensed copy at
github.com/apache/incubator-kie, folder optaplanner-examples/data/examination/import.

What was decided before the first run:
- Every hard rule in the files is kept: no student in two places, seats, exam lengths, "after",
  "same time", "not the same time", and exams that need a hall to themselves. On top of those, Replan's
  own rules: at most two exams a day for any student, and a day's notice (three exam times) of a new time.
- The files hold the problem, not the timetable that was used, so `first_timetable` makes a valid one.
- They list Saturdays as normal exam days and name no invigilators, so those two rules are not tested here.
- The disruptions are the worst ones: for each session, the hall and day with the most students,
  on each of the five days where that number is highest. The hall is found closed that morning.
"""

from __future__ import annotations

import argparse
import gzip
import json
import platform
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from replan.checker import check
from replan.models import AFTER, APART, NO_SATURDAY, TOGETHER, Booking, Exam, Hall, Link, Situation, Slot, University
from replan.real import FILE as PACKED
from replan.solver import SolverTimeout, repair

HERE = Path(__file__).parent
WEB = HERE.parent / "replan" / "web" / "data" / "real.json"
LIMIT = 60  # seconds for each option, as on the live site
RELAXED = frozenset({NO_SATURDAY})
KINDS = {"AFTER": AFTER, "EXCLUSION": APART, "EXAM_COINCIDENCE": TOGETHER}


def read(text: str, name: str) -> University:
    """Read the competition's file format."""
    parts: dict[str, list[list[str]]] = {}
    for line in text.splitlines():
        if heading := re.match(r"\s*\[(\w+)", line):
            here = parts.setdefault(heading[1], [])
        elif line.strip():
            here.append([x.strip() for x in line.split(",")])

    halls = {f"R{n}": Hall(f"R{n}", f"Room {n}", int(seats), True, shared=True) for n, (seats, *_) in enumerate(parts["Rooms"])}
    slots = {}
    for n, (day, start, minutes, *_) in enumerate(parts["Periods"]):
        d = date(*reversed([int(x) for x in day.split(":")]))
        slots[f"T{n}"] = Slot(f"T{n}", n, d.isoformat(), d.strftime("%a"), start[:5], int(minutes))
    assert [s.date + s.start for s in slots.values()] == sorted(s.date + s.start for s in slots.values())

    alone = {f"E{exam}" for exam, *_ in parts.get("RoomHardConstraints", [])}
    exams = {f"E{n}": Exam(f"E{n}", f"Exam {n}", frozenset(students), 0, minutes=int(minutes), alone=f"E{n}" in alone)
             for n, (minutes, *students) in enumerate(parts["Exams"])}
    links = []
    for a, kind, b in parts.get("PeriodHardConstraints", []):
        link = Link(KINDS[kind], f"E{a}", f"E{b}")
        if link.kind == TOGETHER and exams[link.first].students & exams[link.second].students:
            continue  # the competition's own rule: exams that share students are never held together
        links.append(link)
    return University(name, halls, slots, {}, exams, tuple(links))


def first_timetable(uni: University, seed: int = 1, steps: int = 60_000) -> dict[str, Booking]:
    """Place exams one at a time, the most awkward first. When one doesn't fit, it pushes out the exams
    in its way, which then have to find somewhere else. Being pushed out makes an exam harder to push again."""
    rng = random.Random(seed)
    exams_of, links_of = defaultdict(set), defaultdict(list)
    for e, exam in uni.exams.items():
        for student in exam.students:
            exams_of[student].add(e)
    for link in uni.links:
        links_of[link.first].append(link)
        links_of[link.second].append(link)
    combos_of, clashes = defaultdict(list), defaultdict(set)
    for combo in map(frozenset, sorted({tuple(sorted(c)) for c in exams_of.values() if len(c) > 1})):  # the same order every run
        for e in combo:
            combos_of[e].append(combo - {e})
            clashes[e] |= combo - {e}
    size = {e: len(x.students) for e, x in uni.exams.items()}
    slots = list(uni.slots.values())
    weight: Counter[str] = Counter({e: 1 for e in uni.exams})
    at: dict[str, tuple[str, str]] = {}
    in_slot, in_hall = defaultdict(set), defaultdict(set)
    waiting = set(uni.exams)

    def in_the_way(e: str, slot: Slot, busy: dict[str, list[set[str]]]) -> set[str]:
        out = clashes[e] & in_slot[slot.id]
        for others in busy.get(slot.date, ()):
            left = sorted(others - out, key=lambda x: (weight[x], x))
            out |= set(left[:max(0, len(left) - 1)])
        for link in links_of[e]:
            other = link.second if e == link.first else link.first
            if other in at:
                first, second = (slot.index, uni.slots[at[other][0]].index)[::1 if e == link.first else -1]
                if (first <= second if link.kind == AFTER else first == second if link.kind == APART else first != second):
                    out.add(other)
        return out

    for _ in range(steps):
        if not waiting:
            return {e: Booking(*at[e], frozenset()) for e in uni.exams}
        e = max(sorted(waiting), key=lambda e: (weight[e], len(clashes[e]) + size[e]))
        busy = defaultdict(list)
        for others in combos_of[e]:
            there = defaultdict(set)
            for x in others:
                if x in at:
                    there[uni.slots[at[x][0]].date].add(x)
            for day, group in there.items():
                if len(group) > 1:
                    busy[day].append(group)
        best = None
        for slot in slots:
            if slot.minutes and uni.exams[e].minutes > slot.minutes:
                continue
            out = in_the_way(e, slot, busy)
            for h, hall in uni.halls.items():
                if hall.capacity < size[e]:
                    continue
                here = in_hall[slot.id, h] - out
                extra, room = set(), hall.capacity - size[e] - sum(size[x] for x in here)
                if uni.exams[e].alone or any(uni.exams[x].alone for x in here):
                    extra, room = set(here), hall.capacity - size[e]
                for x in sorted(here - extra, key=lambda x: (weight[x] / max(size[x], 1), x)):
                    if room >= 0:
                        break
                    extra.add(x)
                    room += size[x]
                price = (sum(weight[x] for x in out | extra), rng.random() if not out | extra else room + rng.random())
                if best is None or price < best[0]:
                    best = price, slot.id, h, out | extra
        assert best, f"{e} fits nowhere"
        _, s, h, out = best
        for x in out:
            old = at.pop(x)
            in_slot[old[0]].discard(x)
            in_hall[old].discard(x)
            waiting.add(x)
            weight[x] += 1
        at[e] = s, h
        in_slot[s].add(e)
        in_hall[s, h].add(e)
        waiting.discard(e)
    raise RuntimeError(f"{len(waiting)} exams still have no place")


def worst_closures(uni: University, timetable: dict[str, Booking], count: int = 5) -> list[tuple[str, str, Situation]]:
    hit = Counter()
    for e, b in timetable.items():
        hit[uni.slots[b.slot].date, b.hall] += len(uni.exams[e].students)
    worst: dict[str, str] = {}
    for (day, hall), _ in sorted(hit.items(), key=lambda x: (-x[1], x[0])):
        worst.setdefault(day, hall)
    found = []
    for day, hall in list(worst.items())[:count]:
        slots = [s for s in uni.slots.values() if s.date == day]
        found.append((day, hall, Situation(frozenset((hall, s.id) for s in slots), now=min(s.index for s in slots))))
    return found


def measure(path: Path) -> dict:
    uni = read(path.read_text(encoding="latin-1"), path.stem)
    start = first_timetable(uni)
    assert not check(uni, start, relaxed=RELAXED), "the starting timetable must be valid"
    cases = []
    for day, hall, situation in worst_closures(uni, start):
        hit = [e for e, b in start.items() if (b.hall, b.slot) in situation.closed_halls]
        began = time.monotonic()
        try:
            plans, late = repair(uni, start, situation, RELAXED, seconds=LIMIT), False
        except SolverTimeout:
            plans, late = [], True
        cases.append({
            "day": day, "hall": hall, "seats": uni.halls[hall].capacity, "exams_hit": len(hit),
            "students_hit": len(set().union(*(uni.exams[e].students for e in hit))),
            "seconds": round(time.monotonic() - began, 1), "out_of_time": late, "options": len(plans),
            "proven": sum(p.proven_best for p in plans),
            "problems": sum(len(check(uni, p.timetable, situation, start, RELAXED)) for p in plans),
            "best": plans and {"new_time": len(plans[0].new_time), "new_hall": len(plans[0].new_hall),
                               "students_new_time": plans[0].students_new_time, "students_earlier": plans[0].students_earlier} or None})
        print(path.stem, cases[-1], flush=True)
    return {"name": path.stem, "exams": len(uni.exams), "students": len({s for x in uni.exams.values() for s in x.students}),
            "enrolments": sum(len(x.students) for x in uni.exams.values()), "halls": len(uni.halls), "times": len(uni.slots),
            "links": len(uni.links), "cases": cases}


def fate(case: dict) -> str:
    return "repaired" if case["options"] else "late" if case["out_of_time"] else "impossible"


def web_copy(data: dict) -> dict:
    """What the home page shows, worked out from the results so that the two can't disagree."""
    sessions = data["sessions"]
    cases = [c for s in sessions for c in s["cases"]]
    assert not any(c["problems"] for c in cases)
    count = Counter(map(fate, cases))
    return {
        "most_students": max(s["students"] for s in sessions), "closures": len(cases),
        **{k: count[k] for k in ("repaired", "impossible", "late")},
        "options": sum(c["options"] for c in cases), "proven": sum(c["proven"] for c in cases),
        "typical": statistics.median(c["seconds"] for c in cases), "slowest": max(c["seconds"] for c in cases),
        "sessions": [{"exams": s["exams"], "students": s["students"], "halls": s["halls"], "fates": sorted(map(fate, s["cases"]), key=("repaired", "late", "impossible").index),
                      "typical": statistics.median(c["seconds"] for c in s["cases"])} for s in sorted(sessions, key=lambda s: -s["students"])],
    }


def report(data: dict) -> str:
    web = web_copy(data)
    rows = ["| File | Exams | Students | Exam places | Halls | Times | Linked exams | Repaired | No repair exists | Out of time | Typical | Slowest |", "|---|" + "---:|" * 11]
    for s in data["sessions"]:
        count, took = Counter(map(fate, s["cases"])), [c["seconds"] for c in s["cases"]]
        rows.append(f"| `{s['name']}` | {s['exams']:,} | {s['students']:,} | {s['enrolments']:,} | {s['halls']} | {s['times']} | {s['links']} | {count['repaired']} of {len(took)}"
                    f" | {count['impossible']} | {count['late']} | {statistics.median(took):.1f} s | {max(took):.1f} s |")
    each = ["| File | Day | Hall seats | Exams hit | Students hit | Result | Options (proven best) | Moved to a new time | Seconds |", "|---|---|---:|---:|---:|---|---:|---:|---:|"]
    for s in data["sessions"]:
        for c in s["cases"]:
            moved = f"{c['best']['students_new_time']:,} students, {c['best']['students_earlier']:,} earlier" if c["best"] else ""
            each.append(f"| `{s['name'][-4:]}` | {c['day']} | {c['seats']:,} | {c['exams_hit']} | {c['students_hit']:,} | {dict(repaired='Repaired', late='Out of time', impossible='No repair exists')[fate(c)]}"
                        f" | {c['options']} ({c['proven']}) | {moved} | {c['seconds']} |")
    return f"""# Repairs on real exam sessions

Made by `python -m evals.real` on {data['machine']}, one processor core per repair, up to {data['limit']} seconds for each option. No AI is involved: this tests the solver and the checker.

The enrolments, rooms and exam times are from the examination track of the
[2007 International Timetabling Competition](https://orca.cardiff.ac.uk/id/eprint/11333/), which its authors describe as real-world instances.
In each session the busiest hall was found closed one morning, for the whole day. That was done for the five worst days, so these are the hardest closures, not typical ones.

**Of {web['closures']} closures, {web['repaired']} were repaired, {web['impossible']} were proven to have no repair, and {web['late']} ran out of time.** `checker.py`, which shares no scheduling
code with the solver, passed all {web['options']} options. {web['proven']} of them were proven to move students as little as possible, given the options before them.

{chr(10).join(rows)}

"No repair exists" is an answer, not a failure: with the hall gone, no timetable keeps every rule. The app then shows which rule could bend and what it would cost.
`exam_comp_set4` has a single hall, so closing it for a day leaves nowhere to go.
A search that needs nearly all of its {data['limit']} seconds can end either way from one run to the next.

## What was decided before the first run

The test and the way closures are chosen were committed before the first repair was run. After it, the search was made faster and exactly repeatable, and these are the results of the final version on the same rule.

- Every hard rule in the files is kept: no student in two places at once, seats, exam lengths, exams that must come after, with or apart from another, and exams that need a hall to themselves.
- On top of those, Replan's own rules: at most two exams a day for any student, and a day's notice (three exam times) of a new time.
- The files hold the problem, not the timetable that was used, so `first_timetable` in `evals/real.py` makes a valid one to start from.

## What this does not show

- The files name no invigilators and treat Saturday as a normal exam day, so those two rules are not tested here.
- Some files list the same rooms, so eight sessions does not mean eight universities.
- These runs used the solver and checker only. The website offers one of the sessions, `exam_comp_set3`, with the agents too, but the agents were not scored on it.

`tests/test_shared.py` checks `replan/shared.py`, which solved these, against the exact model on random small universities.

## Every closure

{chr(10).join(each)}
"""


def pack(uni: University) -> None:
    """Save a session and its starting timetable as one small file."""
    number = lambda key: int(key[1:])
    timetable = first_timetable(uni)
    raw = {
        "halls": [h.capacity for h in uni.halls.values()], "slots": [[s.date, s.start, s.minutes] for s in uni.slots.values()],
        "exams": [[x.minutes, int(x.alone), sorted(map(int, x.students))] for x in uni.exams.values()],
        "links": [[x.kind, number(x.first), number(x.second)] for x in uni.links],
        "timetable": [[number(timetable[e].slot), number(timetable[e].hall)] for e in uni.exams],
    }
    PACKED.write_bytes(gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), 9, mtime=0))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=4, help="sessions measured at once; keep it below your number of cores")
    parser.add_argument("--pack", action="store_true", help="only pack exam_comp_set3 for the website")
    given = parser.parse_args()
    if given.pack:
        return pack(read((given.folder / "exam_comp_set3.exam").read_text(encoding="latin-1"), "exam_comp_set3"))
    files = sorted(given.folder.glob("exam_comp_set*.exam"))
    with ProcessPoolExecutor(given.workers) as pool:
        data = {"machine": f"{platform.system()} {platform.machine()}", "limit": LIMIT, "sessions": list(pool.map(measure, files))}
    (HERE / "results" / "real.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    (HERE / "REAL.md").write_text(report(data), encoding="utf-8")
    WEB.write_text(json.dumps(web_copy(data)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
