"""How well does the live AI understand an officer's objections?  python -m evals.objections https://the-site

Plays the 20 objections in objections.json through a running site, as a visitor would, five to a run.
An objection is right if the limits rule out exactly the places the expected answer rules out, whatever
words the agent chose. Every option that comes back is checked here again, on this computer.
Nothing is ever approved, so the site's timetable must not change.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx

from replan.checker import check
from replan.limits import bar
from replan.models import FLEXIBLE_RULES, Situation
from replan.sample import load_timetable, load_university
from replan.store import situation_from_json, timetable_from_json

HERE = Path(__file__).parent
CASES = HERE / "objections.json"
RESULTS = HERE / "results" / "objections.json"
PER_RUN = 5  # the most one run accepts
FLOOD = "Flooded hall"


def same(expected: list[dict] | None, answer: dict | None) -> bool:
    """Do both rule out the same places? Asking instead is right only when asking was expected."""
    if answer is None or bool(answer["question"]) != (expected is None):
        return False
    if expected is None:
        return True
    uni, original = load_university(), load_timetable()
    return bar(uni, original, Situation(), expected) == bar(uni, original, Situation(), answer["limits"])


def broken_options(waiting: dict) -> list[str]:
    """Rules broken by any option on offer, by this computer's own checker. A bent rule must have been approved."""
    uni, original = load_university(), load_timetable()
    situation, relaxed = situation_from_json(waiting["situation"]), frozenset(waiting.get("relaxed", FLEXIBLE_RULES))
    options = waiting.get("options") or []
    return [v.message for o in options for v in check(uni, timetable_from_json(o["timetable"]), situation, original, relaxed)]


def play(site: str, cases: list[dict]) -> list[dict]:
    """One run of the flood example, with these objections one after another."""
    found = []
    with httpx.Client(base_url=site, timeout=30) as web:
        world = web.get("/api/state").json()
        flood = next(e for e in world["examples"] if e["title"] == FLOOD)

        def wait(run: str) -> dict:
            while (view := web.get(f"/api/runs/{run}").json())["running"]:
                time.sleep(1)
            return view

        def reply(value) -> dict:
            web.post(f"/api/runs/{run}/answer", json={"reply": value, "faults": []}).raise_for_status()
            return wait(run)

        run = web.post("/api/runs", json={"report": flood["report"], "now": flood["now"], "faults": []}).raise_for_status().json()["id"]
        view = wait(run)
        for case in cases:
            seen, started = len(view["events"]), time.monotonic()
            view = reply({"object": case["objection"]})
            new = view["events"][seen:]
            answer = next((e["answer"] for e in new if e["agent"] == "intake" and e["event"] == "answer"), None)
            waiting = view["waiting"] or {}
            found.append({
                **{k: case[k] for k in ("id", "kind", "objection", "expected")}, "answer": answer, "right": same(case["expected"], answer),
                "mode": view["ai"]["mode"], "models": sorted({e["model"] for e in new if e["event"] == "call"}),
                "led_to": {"plan": "options", "tradeoff": "a rule to bend"}.get(waiting.get("type"), view["status"]),
                "said": waiting.get("error"), "broken": broken_options(waiting), "options": len(waiting.get("options") or []),
                "seconds": round(time.monotonic() - started, 1), "dollars": round(sum(e.get("dollars", 0) for e in new), 6),
                "failures": Counter(e["event"] for e in new if e["event"] in ("rejected", "model_failed", "fallback", "switched")),
            })
            if waiting.get("type") == "tradeoff":  # keep every rule, which brings the earlier options back
                view = reply({"approve": False})
        after = web.get("/api/state").json()
        changed = after["version"] != world["version"] or after["timetable"] != world["timetable"]
    return [{**f, "timetable_changed": changed} for f in found]


def main() -> None:
    site, cases = sys.argv[1].rstrip("/"), json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    groups = [cases[n::len(cases) // PER_RUN] for n in range(len(cases) // PER_RUN)]  # one of each kind in every run
    with ThreadPoolExecutor(len(groups)) as pool:
        results = sorted((r for group in pool.map(lambda g: play(site, g), groups) for r in group), key=lambda r: [c["id"] for c in cases].index(r["id"]))
    data = {"ran": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "results": results}
    out = RESULTS if all(r["mode"] == "live" for r in results) else RESULTS.with_suffix(".practice.json")
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for r in results:
        print("right" if r["right"] else "WRONG", r["id"], "|", r["objection"], "|", json.dumps(r["answer"], ensure_ascii=False) if not r["right"] else "", r["led_to"], r["seconds"], dict(r["failures"]))
    print(sum(r["right"] for r in results), "of", len(results), "right;", sum(bool(r["broken"]) for r in results), "with a broken option;",
          sum(r["timetable_changed"] for r in results), "changed the timetable; $", round(sum(r["dollars"] for r in results), 4), "->", out.name)


if __name__ == "__main__":
    main()
