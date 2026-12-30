"""Does the reviewer agent catch misreadings?  python -m evals.reviewer https://the-site [planted | clean]

Two tests, on the real university notices in notices.json, through a running site:

  planted  For each notice whose closures are plain, the site's failure tests plant a mistake in the first
           agent's answer: the wrong day, the wrong hall, something left out, or one hall too many. Two kinds
           for each notice, taken in turn. Does the reviewer object, and does the reading end up right?
  clean    All 15 notices with nothing planted. Does it object to a reading that was right?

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


def plan() -> dict[str, list[tuple[dict, tuple[str, ...]]]]:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["notices"]
    plain = [c for c in cases if not c["may_ask"] and any(w["must"] for w in c["halls"].values())]
    return {
        "planted": [(c, (KINDS[(2 * n + k) % 4],)) for n, c in enumerate(plain) for k in range(2)],
        "clean": [(c, ()) for c in cases],
    }


def main() -> None:
    site, parts = sys.argv[1].rstrip("/"), sys.argv[2:] or ["planted", "clean"]
    todo = {part: plan()[part] for part in parts}
    with ThreadPoolExecutor(4) as pool:
        done = {part: list(pool.map(lambda job: play(site, *job), jobs)) for part, jobs in todo.items()}
    live = all(r["mode"] == "live" for rows in done.values() for r in rows)
    out = RESULTS if live else RESULTS.with_suffix(".practice.json")
    before = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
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
