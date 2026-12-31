"""Does the reviewer agent catch misreadings?  python -m evals.reviewer https://the-site [planted | again | clean | clean_again]

Four parts, on the real university notices in notices.json, through a running site:

  planted  For each notice whose closures are plain, the site's failure tests plant a mistake in the first
           agent's answer: the wrong day, the wrong hall, something left out, or one hall too many. Two kinds
           for each notice, taken in turn. Does the reviewer object, and does the reading end up right?
  again    The planted runs that tested nothing, once more: nothing was planted because the first agent only asked
           a question, or no AI model answered.
  clean    All 15 notices with nothing planted. Does it object to a reading that was right?
  clean_again  The clean runs in which Google answered neither agent, or only the first, once more.

A reading is scored as in notices.py. Nothing is ever approved.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from evals.notices import CASES, HERE, play

KINDS = ("wrong_day", "wrong_hall", "left_out", "one_too_many")
RESULTS = HERE / "results" / "reviewer.json"


def tested(result: dict) -> bool:
    """A mistake was planted, and the reviewer gave an answer."""
    return bool(result["planted"]) and result["objections"] is not None


def unanswered(result: dict) -> bool:
    """No AI model answered: the run fell back to keyword rules, or the reviewer was asked and gave nothing."""
    return result["mode"] != "live" or "reviewer fallback" in result["failures"]


def plan(before: dict) -> dict[str, list[tuple[dict, tuple[str, ...]]]]:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["notices"]
    plain = [c for c in cases if not c["may_ask"] and any(w["must"] for w in c["halls"].values())]
    planted = [(c, (KINDS[(2 * n + k) % 4],)) for n, c in enumerate(plain) for k in range(2)]
    first = before.get("planted", {"results": []})["results"]  # in the same order
    return {
        "planted": planted,
        "again": [job for job, result in zip(planted, first) if not tested(result)],
        "clean": [(c, ()) for c in cases],
        "clean_again": [(c, ()) for c, result in zip(cases, before.get("clean", {"results": []})["results"]) if unanswered(result)],
    }


def main() -> None:
    site, parts = sys.argv[1].rstrip("/"), sys.argv[2:] or ["planted", "clean"]
    out, before = RESULTS, json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    todo = {part: plan(before)[part] for part in parts}
    with ThreadPoolExecutor(2) as pool:  # more would run into the per-minute limits of a free Gemini key
        done = {part: list(pool.map(lambda job: play(site, *job), jobs)) for part, jobs in todo.items()}
    if not any(r["mode"] == "live" for rows in done.values() for r in rows):
        out, before = RESULTS.with_suffix(".practice.json"), {}  # a site with no AI
    ran = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for part, rows in done.items():
        before.setdefault(part, {"ran": ran, "results": rows})  # the first result of each part stands
    out.write_text(json.dumps(before, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for part, rows in done.items():
        for r in rows:
            print(part, r["id"], *r["planted"], "| first", "right" if r["first_right"] else "wrong", "| objections", None if r["objections"] is None else len(r["objections"]),
                  "| asked a person" if r["asked_a_person"] else "", "| final", "right" if r["right"] else "WRONG", r["mode"], r["seconds"], r["failures"])
        print(part, len(rows), "runs:", sum(bool(r["objections"]) for r in rows), "objected to;", sum(r["right"] for r in rows), "right in the end;",
              sum(r["asked_a_person"] for r in rows), "put to a person; $", round(sum(r["dollars"] for r in rows), 4), "->", out.name)


if __name__ == "__main__":
    main()
