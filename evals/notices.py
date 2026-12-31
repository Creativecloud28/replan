"""Can the live AI read reports nobody here wrote?  python -m evals.notices https://the-site

notices.json lists real building notices from universities, with links. Each passage is fetched from
its own page, checked against a fingerprint, and pasted in as the report, word for word. The exam week
around it is made up: real building names from the notice, four invented halls, invented students and
exams, in the week the notice is about. It is loaded through the website, as anyone could.

A notice is right if every closure it must record is there and none that it shouldn't. Times before the
moment it is read don't count, because those exams are over. Nothing is ever approved.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from replan.checker import check
from replan.models import Booking, Exam, Hall, Invigilator, Slot, University
from replan.store import situation_from_json, timetable_from_json
from replan.table import DAYS, read, write

HERE = Path(__file__).parent
CASES = HERE / "notices.json"
RESULTS = HERE / "results" / "notices.json"
INVENTED = ("Main Hall", "Sports Hall", "Assembly Hall", "Lecture Block")
STAFF = "Alder Birch Cedar Elder Hazel Holly Juniper Laurel Linden Maple Myrtle Olive Rowan Sorrel Spruce Tamarind Willow Yew".split()
BROWSER = {"User-Agent": "Mozilla/5.0 (compatible; exam timetable test)"}


def passage(page: str, wanted: dict) -> str:
    """The passage as it stands on its page, with spaces evened out. Stops if a word has changed."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    text = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", page)).split())
    loose = lambda words: r"\s*".join(re.escape(c) for c in words if not c.isspace())
    for start in re.finditer(loose(wanted["starts"]), text):
        for end in re.compile(loose(wanted["ends"])).finditer(text, start.start()):  # the same words may come twice
            if squeezed(found := text[start.start():end.end()]) == wanted["squeezed"]:
                return found
    raise ValueError(f"The passage starting “{wanted['starts']}” is no longer on its page")


def squeezed(text: str) -> str:
    """A fingerprint that ignores spaces, which depend on how a page is taken apart."""
    return hashlib.sha256("".join(text.split()).encode()).hexdigest()


def exam_week(case: dict) -> str:
    """One exam a day in every hall, Monday to Friday, as a CSV file for the website."""
    monday = date.fromisoformat(case["week"])
    slots = {f"{d}-{p}": Slot(f"{d}-{p}", n * 3 + p - 1, (monday + timedelta(n)).isoformat(), d, start)
             for n, d in enumerate(DAYS) for p, start in ((1, "09:00"), (2, "12:30"), (3, "16:00"))}
    halls = {f"H{n}": Hall(f"H{n}", name, 60, True) for n, name in enumerate([*case["halls"], *INVENTED])}
    people = {f"P{n}": Invigilator(f"P{n}", f"{name[::-1][0].upper()}. {name}", 18) for n, name in enumerate(STAFF)}
    exams, timetable = {}, {}
    for n, day in enumerate(DAYS[:5]):
        for k, hall in enumerate(halls):
            code = f"EX{n + 1}{k + 1:02}"
            exams[code] = Exam(code, f"Exam {n + 1}.{k + 1}", frozenset(f"S{k:02}{s:02}" for s in range(30)), 1)
            timetable[code] = Booking(f"{day}-{(n + k) % 3 + 1}", hall, frozenset({f"P{k}"}))
    return write(University("u", halls, slots, people, exams), timetable)


def judge(case: dict, answer: dict | None, uni: University) -> dict:
    """What it recorded, against what the notice says. Only times from the moment of reading count."""
    if answer is None:
        return {"right": False, "missed": [], "wrong": [], "asked": False}
    named = {h.id: h.name for h in uni.halls.values()}
    after = {s for s, slot in uni.slots.items() if slot.index >= uni.slots[case["read_at"]].index}
    closed = {(named[c["hall"]], s) for c in answer["closures"] for s in c["slots"] if s in after}
    must = {(h, s) for h, when in case["halls"].items() for s in when["must"]}
    may = {(h, s) for h, when in case["halls"].items() for s in when["may"]}
    asked = bool(answer["question"])
    missed, wrong = sorted(must - closed), sorted(closed - must - may)
    right = case["may_ask"] if asked else not missed and not wrong and not answer["absences"] and bool(closed or must or may)
    return {"right": right, "missed": [] if asked else missed, "wrong": [] if asked else wrong, "asked": asked}


def play(site: str, case: dict, faults: tuple[str, ...] = ()) -> dict:
    report = passage(httpx.get(case["url"], headers=BROWSER, follow_redirects=True, timeout=40).raise_for_status().text, case["passage"])
    table = exam_week(case)
    uni, original, _ = read(table)
    with httpx.Client(base_url=site, timeout=30) as web:
        web.get("/api/state")
        web.post("/api/timetable", json={"csv": table}).raise_for_status()
        started = time.monotonic()
        run = web.post("/api/runs", json={"report": report, "now": case["read_at"], "faults": list(faults)}).raise_for_status().json()["id"]
        while (view := web.get(f"/api/runs/{run}").json())["running"]:
            time.sleep(1)
        seconds, after = round(time.monotonic() - started, 1), web.get("/api/state").json()["version"]
    said = lambda agent: [e["answer"] for e in view["events"] if e["agent"] == agent and e["event"] == "answer"]
    readings, reviews = said("intake"), said("reviewer")
    answer = readings[-1] if readings else None  # after the reviewer has had its say
    waiting = view["waiting"] or {}
    options = waiting.get("options") or []
    broken = [v.message for o in options for v in check(uni, timetable_from_json(o["timetable"]), situation_from_json(waiting["situation"]), original)]
    # The page's own words stay on the page, so only the length of each quote is kept. The site has already checked them.
    hide = lambda items: [{**x, "quote": f"({len(x['quote'])} characters from the notice)"} for x in items]
    keep = lambda a: a and {**a, "closures": hide(a["closures"]), "absences": hide(a["absences"])}
    return {
        "id": case["id"], **judge(case, answer, uni), "answer": keep(answer), "led_to": waiting.get("type") or view["status"], "options": len(options),
        "first": keep(readings[0]) if readings else None, "first_right": judge(case, readings[0] if readings else None, uni)["right"],
        "planted": [e["kind"] for e in view["events"] if e["event"] == "misread"], "objections": hide(reviews[0]["problems"]) if reviews else None,
        "asked_a_person": any(e["event"] in ("disputed", "larger") for e in view["events"]),
        "broken": broken, "saved_without_approval": after != 1, "mode": view["ai"]["mode"], "seconds": seconds,
        "models": sorted({e["model"] for e in view["events"] if e["event"] == "call"}),
        "dollars": round(sum(e.get("dollars", 0) for e in view["events"]), 6),
        "failures": sorted(f"{e['agent']} {e['event']}" for e in view["events"] if e["event"] in ("rejected", "model_failed", "fallback", "switched")),
    }


def main() -> None:
    site, only = sys.argv[1].rstrip("/"), set(sys.argv[2:])
    cases = [c for c in json.loads(CASES.read_text(encoding="utf-8"))["notices"] if not only or c["id"] in only]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda c: play(site, c), cases))
    data = {"ran": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "results": results}
    out = RESULTS if all(r["mode"] == "live" for r in results) else RESULTS.with_suffix(".practice.json")
    if only and out.exists():  # the site limits live runs per day, so a run may be split. The first result of each notice stands
        before = json.loads(out.read_text(encoding="utf-8"))
        done = {r["id"] for r in before["results"]}
        data = {"ran": before["ran"], "results": before["results"] + [r for r in results if r["id"] not in done]}
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for r in results:
        print("right" if r["right"] else "WRONG", r["id"], r["led_to"], f"{r['options']} options", r["seconds"], r["failures"], "" if r["right"] else json.dumps({k: r[k] for k in ("missed", "wrong", "asked", "answer")}, ensure_ascii=False))
    print(sum(r["right"] for r in results), "of", len(results), "right;", sum(bool(r["wrong"]) for r in results), "recorded a closure the notice doesn't support;",
          sum(bool(r["missed"]) for r in results), "missed one;", sum(bool(r["broken"]) for r in results), "with a broken option; $", round(sum(r["dollars"] for r in results), 4))


if __name__ == "__main__":
    main()
