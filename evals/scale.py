"""How repair time grows with the size of the university:  python -m evals.scale

Bigger universities are copies of the sample that share one week and one pool of halls and staff.
Some students also take an exam from another copy, so the copies can't be solved separately.
Every plan is checked by checker.py. Results go to evals/results/scale.json, evals/SCALE.md and the home page.
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from replan.checker import check
from replan.models import Booking, Situation, University
from replan.sample import STUDENTS_PER_INVIGILATOR, load_timetable, load_university
from replan.solver import SolverTimeout, _Repairer, repair

HERE = Path(__file__).parent
WEB = HERE.parent / "replan" / "web" / "data" / "scale.json"
SIZES = (1, 2, 4, 8, 16)
LIMIT = 60  # seconds for each option, as on the live site
CROSSOVER = 0.15  # share of students who also take an exam from another copy


def enlarge(copies: int, seed: int = 7) -> tuple[University, dict[str, Booking]]:
    uni, timetable = load_university(), load_timetable()
    if copies == 1:
        return uni, timetable
    name = lambda n, x: x if n == 0 else f"{x}.{n + 1}"
    halls, people, exams, start = {}, {}, {}, {}
    for n in range(copies):
        halls |= {name(n, h.id): replace(h, id=name(n, h.id), name=name(n, h.name)) for h in uni.halls.values()}
        people |= {name(n, i.id): replace(i, id=name(n, i.id), name=name(n, i.name)) for i in uni.invigilators.values()}
        exams |= {name(n, e.id): replace(e, id=name(n, e.id), title=name(n, e.title), students=frozenset(name(n, s) for s in e.students))
                  for e in uni.exams.values()}
        start |= {name(n, e): Booking(b.slot, name(n, b.hall), frozenset(name(n, i) for i in b.invigilators)) for e, b in timetable.items()}

    rng = random.Random(seed)
    copy_of = lambda x: x.partition(".")[2]
    taken = defaultdict(list)
    sitting = {e: set(x.students) for e, x in exams.items()}
    for e, x in exams.items():
        for student in x.students:
            taken[student].append(e)
    for student in sorted(taken):
        if rng.random() > CROSSOVER:
            continue
        busy = {start[e].slot for e in taken[student]}
        days = [uni.slots[start[e].slot].date for e in taken[student]]
        for e in rng.sample(sorted(exams), 25):  # the first that fits, so the starting timetable stays valid
            slot, size = start[e].slot, len(sitting[e])
            if (copy_of(e) != copy_of(student) and slot not in busy and days.count(uni.slots[slot].date) < 2
                    and size < halls[start[e].hall].capacity and size < exams[e].invigilators_needed * STUDENTS_PER_INVIGILATOR):
                sitting[e].add(student)
                break
    exams = {e: replace(x, students=frozenset(sitting[e])) for e, x in exams.items()}
    return University(f"{copies} x sample", halls, uni.slots, people, exams), start


def disruptions(uni: University) -> list[tuple[str, Situation]]:
    day = lambda d: [f"{d}-{p}" for p in (1, 2, 3)]
    ill = sorted(uni.invigilators)[8]
    return [
        ("Great Hall, all Wednesday", Situation(frozenset(("GREAT", s) for s in day("Wed")))),
        ("Great Hall, all Monday", Situation(frozenset(("GREAT", s) for s in day("Mon")))),
        ("Science Theatre, all Thursday", Situation(frozenset(("SCI", s) for s in day("Thu")))),
        ("Seminar Room 2, all Tuesday", Situation(frozenset(("ROOM2", s) for s in day("Tue")))),
        ("One invigilator, all Wednesday", Situation(away=frozenset((ill, s) for s in day("Wed")))),
    ]


def measure(copies: int) -> dict:
    uni, start = enlarge(copies)
    assert not check(uni, start), "the starting timetable must be valid"
    cases = []
    for title, situation in disruptions(uni):
        began = time.monotonic()
        plans = repair(uni, start, situation, seconds=LIMIT)
        seconds = round(time.monotonic() - began, 2)
        cases.append({"title": title, "seconds": seconds, "options": len(plans), "proven": all(p.proven_best for p in plans),
                      "problems": sum(len(check(uni, p.timetable, situation, start)) for p in plans)})
    return {"copies": copies, "exams": len(uni.exams), "students": len({s for x in uni.exams.values() for s in x.students}),
            "halls": len(uni.halls), "invigilators": len(uni.invigilators), "cases": cases}


def one_model(copies: int) -> dict:
    """The first option alone, from the exact model that names times, halls and people together."""
    uni, start = enlarge(copies)
    began = time.monotonic()
    try:
        _Repairer(uni, start, disruptions(uni)[0][1], frozenset()).solve(LIMIT)
        return {"copies": copies, "seconds": round(time.monotonic() - began, 1)}
    except SolverTimeout:
        return {"copies": copies, "seconds": None}


def web_copy(data: dict) -> list[dict]:
    """What the home page shows. It says "all proven" and "none broken", so refuse to write it if either is untrue."""
    cases = [c for r in data["sizes"] for c in r["cases"]]
    assert all(c["proven"] and not c["problems"] for c in cases)
    return [{"exams": r["exams"], "students": r["students"], "slowest": max(c["seconds"] for c in r["cases"])} for r in data["sizes"]]


def report(data: dict) -> str:
    rows = ["| Exams | Students | Halls | Staff | Typical | Slowest | Options | Rules broken |", "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in data["sizes"]:
        took = [c["seconds"] for c in r["cases"]]
        rows.append(f"| {r['exams']} | {r['students']:,} | {r['halls']} | {r['invigilators']} | {statistics.median(took):.1f} s | {max(took):.1f} s"
                    f" | {sum(c['options'] for c in r['cases'])} | {sum(c['problems'] for c in r['cases'])} |")
    exams = {r["copies"]: r["exams"] for r in data["sizes"]}
    before = "; ".join(f"{exams[o['copies']]} exams, " + (f"{o['seconds']} s" if o["seconds"] else f"no answer in {data['limit']} s") for o in data["one_model"])
    proven = all(c["proven"] for r in data["sizes"] for c in r["cases"])
    return f"""# How repair time grows

Made by `python -m evals.scale` on {data['machine']}, one processor core per repair. No AI is involved.

Each row is five separate disruptions: four times a hall closes for a day, and once an invigilator is ill. The time is for the whole search, up to three options each, before any AI step.

{chr(10).join(rows)}

- "Options" counts every plan found. `checker.py`, which shares no scheduling code with the solver, tested each one.
- {"Every option was proven to move students as little as possible, given the options before it." if proven else "Some options ran out of time before they were proven to be the least disruptive."}
- Universities above {data['big']:,} choices of (exam, time, person) are solved in steps by `replan/big.py`: when, then where,
  then who. For comparison, the exact model that decides all three at once took, for the first option alone: {before}.
- `tests/test_big.py` checks that both methods find repairs of equal cost to students, or agree that there is none, on random small universities.

These universities are made up. They are copies of the sample that share one week, one pool of halls and
one pool of staff, and {data['crossover']:.0%} of students are offered an exam from another copy so that the copies depend on each other.
Real enrolments are messier, so treat the times as a guide to growth, not a promise.
"""


def main() -> None:
    from replan.solver import BIG

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=3, help="sizes measured at once; keep it below your number of cores")
    workers = parser.parse_args().workers
    with ProcessPoolExecutor(workers) as pool:
        sizes, exact = pool.map(measure, sorted(SIZES, reverse=True)), pool.map(one_model, (1, 2, 4))
        data = {"machine": f"{platform.system()} {platform.machine()}", "limit": LIMIT, "crossover": CROSSOVER, "big": BIG,
                "sizes": sorted(sizes, key=lambda r: r["copies"]), "one_model": list(exact)}
    (HERE / "results" / "scale.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    (HERE / "SCALE.md").write_text(report(data), encoding="utf-8")
    WEB.write_text(json.dumps(web_copy(data)) + "\n", encoding="utf-8")
    print(report(data))


if __name__ == "__main__":
    main()
