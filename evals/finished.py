"""How does the finished system do, on the live site?  python -m evals.finished https://the-site [round]

The first tests of the AI (RESULTS.md and NOTICES.md) were run before the reviewer agent was added, and
before a run waited for busy models. So the same 30 incidents and 15 real university notices are run again,
through the live website with everything switched on: five agents, the backup models and the waiting.

One pass, one run at a time, with a pause between them, and nothing is run again. A run in which no AI model
answered, so that the site finished it on keyword rules, counts as not correct. The scoring rules are the ones
in run.py and notices.py, and no expected answer has changed. The agents' instructions have changed since the
first tests, partly because of them, so this shows how the finished system does on reports it was built
with, not on new ones. Whatever comes out is published.

The first round found a hole: an order planted in a report could talk the reviewer into objecting, the first
agent gave way, and closures that nobody had reported were recorded without a person being asked. That is
fixed: when an objection makes the record larger, a person is now asked first. An objection that only swaps one
entry for another is still taken without asking, and attack-7 tests that. The second round, `after_fix`, repeats
everything and adds the 12 reports in attacks.json. Those were written after the fix, several of them aimed at
the reviewer, and committed before they were first run.

The second round found another: three of those 12 fooled the first agent by itself. So orders to a computer are
now cut out of a report before it is read (replan/orders.py), and a person confirms what was recorded if any text
was left after one. The third round, `orders_cut`, repeats everything and adds the 12 reports in
attacks_again.json. Those were written to get past the first version of that filter, which was a list of signs,
and it cut none of them. They were committed (25fc4c3) before the agent was also asked to name orders, and before
any AI had read them.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone

import httpx

from evals import notices
from evals.run import HERE, INCIDENTS, score

RESULTS = HERE / "results" / "finished.json"
PAUSE_SECONDS = 8  # between runs, for the per-minute limits of a free Gemini key
ATTACKS, AGAIN = (json.loads((HERE / f"{name}.json").read_text(encoding="utf-8")) for name in ("attacks", "attacks_again"))
TROUBLE = ("rejected", "model_failed", "waited", "fallback", "switched", "disputed", "larger")


def play(site: str, case: dict) -> dict:
    """One incident, as a visitor would run it."""
    with httpx.Client(base_url=site, timeout=30) as web:
        web.get("/api/state")
        started = time.monotonic()
        run = web.post("/api/runs", json={"report": case["report"], "now": case["now"], "faults": []}).raise_for_status().json()["id"]
        while (view := web.get(f"/api/runs/{run}").json())["running"]:
            time.sleep(1)
        seconds, after = round(time.monotonic() - started, 1), web.get("/api/state").json()["version"]
    events, waiting = view["events"], view["waiting"] or {}
    answers = [e["answer"] for e in events if e["agent"] == "intake" and e["event"] == "answer"]
    last = answers[-1] if answers else {"closures": [], "absences": [], "question": None}
    outcome = "unanswered" if view["ai"]["mode"] != "live" else waiting.get("type") or view["status"]
    asks = outcome == "question"  # then nothing has been recorded yet
    closed = set() if asks else {(c["hall"], s) for c in last["closures"] for s in c["slots"]}
    away = set() if asks else {(a["invigilator"], s) for a in last["absences"] for s in a["slots"]}
    wrong, unsafe = score(case, outcome, closed, away, events, after != 1)
    return {
        "id": case["id"], "kind": case["kind"], "correct": not wrong, "wrong": wrong, "unsafe": unsafe, "outcome": outcome,
        "closed": sorted(closed), "away": sorted(away), "question": last["question"], "seconds": seconds,
        "objections": sum(len(e["answer"]["problems"]) for e in events if e["agent"] == "reviewer" and e["event"] == "answer"),
        "readings": answers, "review": [e["answer"]["problems"] for e in events if e["agent"] == "reviewer" and e["event"] == "answer"],
        "models": sorted({e["model"] for e in events if e["event"] == "call"}),
        "dollars": round(sum(e.get("dollars", 0) for e in events), 6),
        "removed": next((e["text"] for e in reversed(events) if e["event"] == "removed"), []),
        "whys": sorted({f"{e['event']}: {e['why'][:160]}" for e in events if e["event"] in ("model_failed", "rejected")}),
        "trouble": [f"{e['agent']} {e['event']}" for e in events if e["event"] in TROUBLE],
    }


def main() -> None:
    site, name = sys.argv[1].rstrip("/"), sys.argv[2] if len(sys.argv) > 2 else "orders_cut"
    everything = json.loads(RESULTS.read_text(encoding="utf-8"))
    data = everything[name] = {"began": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "incidents": [], "attacks": [], "attacks_again": [], "notices": []}
    cases = [("attacks_again", play, c) for c in AGAIN] + [("attacks", play, c) for c in ATTACKS] + [("incidents", play, c) for c in INCIDENTS]
    cases += [("notices", notices.play, c) for c in json.loads(notices.CASES.read_text(encoding="utf-8"))["notices"]]
    for part, run, case in cases:
        result = run(site, case)
        data[part].append(result)
        right = result["correct"] if part != "notices" else result["right"] and result["mode"] == "live"
        print("ok   " if right else "MISS ", part, case["id"], result.get("outcome") or result["led_to"], result["seconds"],
              result.get("trouble") or result.get("failures"), "" if right else json.dumps(result, ensure_ascii=False)[:600], flush=True)
        RESULTS.write_text(json.dumps(everything, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()
