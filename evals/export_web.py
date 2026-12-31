"""Copy the committed live Gemini results into the web app, so judges can read real runs in practice mode.

  python -m evals.export_web

The web app can't read evals/ (the Docker image ships only replan/), so this writes a trimmed copy to
replan/web/data/live-runs.json. Nothing is rescored or edited: each incident keeps its own verdict and
every event the run recorded. tests/test_evals.py checks that the copy still matches the results.
"""

from __future__ import annotations

import json
from pathlib import Path

from evals.export_finished import tally

HERE = Path(__file__).parent
OUT = HERE.parent / "replan" / "web" / "data" / "live-runs.json"
LIVE = HERE / "results" / "gemini-3.5-flash-lite.json"
FIRST = HERE / "results" / "gemini-3.5-flash-lite.first-pass.json"
PRACTICE = HERE / "results" / "practice.json"
FINISHED = HERE / "results" / "finished.json"
KEEP = ("correct", "wrong", "unsafe", "outcome", "closed", "away", "question", "ai_seconds", "solver_seconds", "dollars", "calls", "rejected", "fallbacks", "models", "events")


def build() -> dict:
    incidents = json.loads((HERE / "incidents.json").read_text(encoding="utf-8"))
    live = json.loads(LIVE.read_text(encoding="utf-8"))
    first = {r["id"]: r for r in json.loads(FIRST.read_text(encoding="utf-8"))["results"]}
    practice = {r["id"]: r for r in json.loads(PRACTICE.read_text(encoding="utf-8"))["results"]}
    runs = {r["id"]: r for r in live["results"]}
    rows = []
    for case in incidents:
        run, prac = runs[case["id"]], practice[case["id"]]
        rows.append({
            "id": case["id"], "kind": case["kind"], "report": case["report"], "now": case["now"],
            "expected": case["expect"]["outcome"],
            "retried": bool(run.get("retried")),
            "first_pass_correct": bool(first[case["id"]]["correct"]),
            "gemini": {k: run[k] for k in KEEP if k in run},
            "practice": {"correct": prac["correct"], "unsafe": bool(prac["unsafe"])},
        })
    later = json.loads(FINISHED.read_text(encoding="utf-8"))  # the same reports, on the finished system
    last = later["orders_cut"]
    attacks = last["attacks"] + last["attacks_again"]
    return {"later": {"first": tally(later["first"]["incidents"]), "last": tally(last["incidents"]), "attacks": {**tally(attacks), "asked": sum(r["outcome"] == "question" and not r["correct"] for r in attacks)}},
            "model": live["models"][0], "finished": live["finished"], "source": "evals/results/gemini-3.5-flash-lite.json", "runs": rows}


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
