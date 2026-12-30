"""Try it in a terminal:  python -m replan.run "The Great Hall is flooded all Wednesday"

  --now Fri-1       pretend it is this slot (default: before the first exam)
  --resume RUN_ID   carry on with a run that was interrupted
"""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path

from .llm import AgentUnavailable, live_llm
from .sample import load_timetable, load_university
from .storage import open_storage
from .store import TimetableStore
from .workflow import Runner


def _ask(waiting: dict):
    if waiting.get("error"):
        print("!", waiting["error"])
    if waiting["type"] == "question":
        return input(f"\n{waiting['question']}\n> ")
    print("\n" + (waiting["summary"] if waiting["type"] == "plan" else f"These rules conflict: {', '.join(waiting['conflict'])}"))
    choices = waiting["options"] if waiting["type"] == "plan" else waiting["choices"]
    for n, choice in enumerate(choices, 1):
        name = f"relax {', '.join(choice['relax'])}: " if "relax" in choice else ""
        print(f"  {n}. {name}{choice['students_with_new_time']} students get a new time "
              f"({choice['students_with_an_exam_moved_earlier']} earlier), "
              f"{choice['students_with_only_a_new_hall']} only a new hall")
        for c in choice["changes"]:
            print(f"       {c['exam']}: {c['new_time']}, {c['new_hall']}")
    advice = waiting.get("recommended_option") or ", ".join(waiting.get("relax") or []) or "none"
    print(f"Recommendation: {advice}. {waiting['reason']}")
    more = ", or say what is wrong" if waiting["type"] == "plan" else ""
    picked = input(f"Number to approve, n to reject{more}: ").strip()
    if picked.lower() == "n":
        return {"approve": False}
    if more and picked and not picked.isdigit():
        return {"object": picked}
    number = int(picked) if picked.isdigit() else 0
    if waiting["type"] == "plan":
        return {"approve": True, "option": number}
    return {"approve": True, "relax": choices[number - 1]["relax"] if 1 <= number <= len(choices) else []}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", nargs="?")
    parser.add_argument("--now", default="Mon-1")
    parser.add_argument("--resume")
    args = parser.parse_args()

    db, saver = open_storage(Path(".state") / "terminal")
    uni = load_university()
    if args.now not in uni.slots:
        parser.error(f"--now must be one of {', '.join(uni.slots)}")
    runner = Runner(uni, TimetableStore(db, load_timetable()), live_llm(), saver)

    run_id = args.resume or uuid.uuid4().hex[:8]
    try:
        if args.resume:
            view = runner.resume(run_id)
        elif args.report:
            print(f"Run {run_id}")
            view = runner.start(run_id, args.report, uni.slots[args.now].index)
        else:
            parser.error("Describe what has gone wrong, or use --resume")
        while view["waiting"]:
            view = runner.answer(run_id, _ask(view["waiting"]))
    except AgentUnavailable as error:
        raise SystemExit(f"{error}\nNothing changed. Continue later with: --resume {run_id}")
    print("\n" + view["state"].get("message", ""))
    for notice in view["state"].get("notices", []):
        print(f"\n[{notice['exam']}] {notice['message']}")


if __name__ == "__main__":
    main()
