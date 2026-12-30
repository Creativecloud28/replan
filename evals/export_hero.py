"""Build the replay on the landing page from one recorded live Gemini run.

  python -m evals.export_hero

The landing page replays incident misspelled-1 ("teh graet hal is floded all day wensday") exactly as
live Gemini answered it in evals/results. The run recorded each agent's answer but not the exam moves,
so this runs the same solver on the same closures and keeps the option the explainer agent recommended.
The independent checker must pass that plan before it is written. tests/test_evals.py checks both.
"""

from __future__ import annotations

import json
from pathlib import Path

from evals.export_web import build as live_runs
from replan.checker import check
from replan.models import Situation
from replan.sample import load_timetable, load_university
from replan.solver import repair

HERE = Path(__file__).parent
OUT = HERE.parent / "replan" / "web" / "data" / "hero-run.json"
RUN = "misspelled-1"


def recorded() -> dict:
    return next(r for r in live_runs()["runs"] if r["id"] == RUN)


def build() -> dict:
    run = recorded()
    uni, original = load_university(), load_timetable()
    situation = Situation(closed_halls=frozenset(map(tuple, run["gemini"]["closed"])), now=uni.slots[run["now"]].index)
    plans = repair(uni, original, situation)
    choice = next(e["answer"]["recommended_option"] for e in run["gemini"]["events"] if e["agent"] == "explainer" and e["event"] == "answer")
    plan = plans[choice - 1]
    broken = check(uni, plan.timetable, situation, original)
    if broken:
        raise RuntimeError(f"The checker rejected the plan: {broken}")
    moved = sorted({*plan.new_time, *plan.new_hall})
    return {
        "run": RUN, "source": "evals/results/gemini-3.5-flash-lite.json", "model": run["gemini"]["models"][0],
        "report": run["report"], "closed": run["gemini"]["closed"], "events": run["gemini"]["events"],
        "ai_seconds": run["gemini"]["ai_seconds"], "dollars": run["gemini"]["dollars"],
        "option": choice, "options": len(plans),
        "students_new_time": plan.students_new_time, "students_earlier": plan.students_earlier,
        "moves": [{"exam": e, "title": uni.exams[e].title, "students": len(uni.exams[e].students),
                   "from": {"hall": original[e].hall, "slot": original[e].slot},
                   "to": {"hall": plan.timetable[e].hall, "slot": plan.timetable[e].slot}} for e in moved],
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
