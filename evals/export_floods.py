"""Solve every flood the landing page offers: each hall, closed for one whole day.

  python -m evals.export_floods

The home page lets a visitor flood any hall on any day and see the repair at once. Solving takes
seconds each, so it is done here, ahead of time, by the same solver the live workflow uses. The
independent checker must pass every plan before it is written. tests/test_evals.py checks them again.

Where no valid timetable exists, the file says which rules collide instead.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from replan.checker import check
from replan.models import Situation
from replan.sample import load_timetable, load_university
from replan.solver import explain, repair

OUT = Path(__file__).parent.parent / "replan" / "web" / "data" / "floods.json"
NOW = 0  # reported at the start of Monday, like the flood example


def situation_for(hall: str, day: str) -> Situation:
    uni = load_university()
    return Situation(closed_halls=frozenset((hall, s.id) for s in uni.slots.values() if s.day == day), now=NOW)


def solve(pair: tuple[str, str]) -> dict:
    hall, day = pair
    uni, original, situation = load_university(), load_timetable(), situation_for(hall, day)
    hit = sorted(e for e, b in original.items() if (b.hall, b.slot) in situation.closed_halls)
    flood = {"hall": hall, "day": day, "hit": hit}
    plans = repair(uni, original, situation, max_plans=1)
    if not plans:
        why = explain(uni, original, situation)
        return {**flood, "possible": False, "rules": sorted(why.conflict)}
    plan = plans[0]
    broken = check(uni, plan.timetable, situation, original)
    if broken:
        raise RuntimeError(f"The checker rejected the plan for {hall} on {day}: {broken}")
    where = lambda b: {"hall": b.hall, "slot": b.slot}
    return {**flood, "possible": True, "best": plan.proven_best,
            "students_new_time": plan.students_new_time, "students_earlier": plan.students_earlier,
            "moves": [{"exam": e, "from": where(original[e]), "to": where(plan.timetable[e])}
                      for e in sorted({*plan.new_time, *plan.new_hall})]}


def main() -> None:
    uni = load_university()
    days = list(dict.fromkeys(s.day for s in uni.slots.values()))
    with ProcessPoolExecutor(max_workers=6) as pool:
        floods = list(pool.map(solve, [(h, d) for h in uni.halls for d in days]))
    # The timetable they all start from. A visitor's own may have changed since.
    original = {e: {"hall": b.hall, "slot": b.slot} for e, b in load_timetable().items()}
    OUT.write_text(json.dumps({"original": original, "floods": floods}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {len(floods)} floods to {OUT}")


if __name__ == "__main__":
    main()
