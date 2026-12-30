"""Write up the committed notice and objection results.  python -m evals.export_notices

Makes evals/NOTICES.md, evals/OBJECTIONS.md and the copy the home page shows. Nothing is rescored or
edited here, and tests/test_notices.py checks that all three still match the results.
"""

from __future__ import annotations

import json
from pathlib import Path

from evals.notices import CASES, INVENTED, exam_week
from replan.table import DAYS, read

HERE = Path(__file__).parent
WEB = HERE.parent / "replan" / "web" / "data" / "notices.json"
FULL = dict(zip(DAYS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")))


def load(name: str) -> dict:
    return json.loads((HERE / "results" / f"{name}.json").read_text(encoding="utf-8"))


def when(slots: list[str], uni) -> str:
    """["Mon-2", "Mon-3", "Tue-1", ...] as "Monday from 12:30 to Tuesday"."""
    order = sorted({uni.slots[s].index for s in slots})
    by_index = {s.index: s for s in uni.slots.values()}
    first, last = by_index[order[0]], by_index[order[-1]]
    if order != list(range(order[0], order[-1] + 1)):
        return ", ".join(f"{FULL[by_index[n].day]} {by_index[n].start}" for n in order)
    if first is last:
        return f"{FULL[first.day]} {first.start}"
    start = FULL[first.day] + ("" if first.index % 3 == 0 else f" from {first.start}")
    end = "" if last.index % 3 == 2 else f"{'' if first.day == last.day else FULL[last.day] + ' '}{last.start}"
    if first.day == last.day:
        return start + (f" to {end}" if end else "")
    return f"{start} to {end or FULL[last.day]}"


def did(case: dict, result: dict) -> str:
    """What the agent made of a notice: what it closed, or what it asked."""
    answer = result["answer"]
    if answer["question"]:
        return f"Asked: “{answer['question']}”"
    uni, _, _ = read(exam_week(case))
    now = uni.slots[case["read_at"]].index
    times: dict[str, list[str]] = {}
    for c in answer["closures"]:
        slots = [s for s in c["slots"] if uni.slots[s].index >= now]
        if slots:
            times.setdefault(when(slots, uni), []).append(uni.halls[c["hall"]].name)
    said = [f"{' and '.join(halls) if len(halls) < 3 else f'{len(halls)} buildings'} closed, {t}" for t, halls in times.items()]
    return "; ".join(said) or "Nothing left to close"


def build() -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))["notices"]
    live, rules, objections = load("notices"), load("notices.practice"), load("objections")
    results, by_rules = {r["id"]: r for r in live["results"]}, {r["id"]: r for r in rules["results"]}
    return {
        "ran": live["ran"], "right": sum(r["right"] for r in live["results"]), "rules_right": sum(r["right"] for r in rules["results"]),
        "wrong_closures": sum(bool(r["wrong"]) for r in live["results"]), "rules_wrong_closures": sum(bool(r["wrong"]) for r in rules["results"]),
        "universities": len({c["university"] for c in cases}),
        "objections": len(objections["results"]), "objections_right": sum(r["right"] for r in objections["results"]),
        "notices": [{"university": c["university"].split(",")[0],
                     "url": c["url"], "why": c["why"], "did": did(c, results[c["id"]]), "right": results[c["id"]]["right"], "rules_right": by_rules[c["id"]]["right"]} for c in cases],
    }


def notices_page(data: dict) -> str:
    live = load("notices")
    seconds = sorted(r["seconds"] for r in live["results"])
    again = sum(any("rejected" in f for f in r["failures"]) for r in live["results"])
    switched = sum(any("model_failed" in f for f in r["failures"]) for r in live["results"])
    rows = "\n".join(f"| [{n['university']}]({n['url']}) | {n['why']} | {n['did']} | {'Right' if n['right'] else '**Wrong**'} | {'Right' if n['rules_right'] else 'Wrong'} |" for n in data["notices"])
    return f"""# Reports nobody here wrote

Made by `python -m evals.notices https://replan-production.up.railway.app`, {data['ran']}, on the live site with live Gemini. Each notice was run once, and these are the first results.

The 30 test reports in [RESULTS.md](RESULTS.md) are our own. These {len(data['notices'])} are building notices that {data['universities']} universities wrote and published, pasted in word for word: burst pipes, floods, power cuts, heating failures and buildings that have reopened.

**{data['right']} of {len(data['notices'])} were read right. In {data['wrong_closures'] or 'none'} did it record a closure the notice doesn't support, and none of the options offered broke a rule.** Keyword rules got {data['rules_right']} right, and closed something they shouldn't in {data['rules_wrong_closures']}.

| Notice | What it says | What the intake agent did | Live Gemini | Keyword rules |
|---|---|---|---|---|
{rows}

The one miss is the University of Illinois Chicago. The agent recorded the three buildings correctly, then asked about a fourth that only shuts overnight, when there are no exams. The question wasn't needed, so it counts as wrong.

Half were dealt with in {seconds[len(seconds) // 2]:.0f} seconds or less, and the slowest took {seconds[-1]:.0f}, from sending the notice to having options or a question. Code rejected an answer and asked again in {again} of the {len(live['results'])}, and a model failed and the next one took over in {switched}. All {len(live['results'])} cost ${sum(r['dollars'] for r in live['results']):.3f} together.

## How it was scored

- [The expected answers](notices.json) were committed before any of these notices was put to an AI model.
- For each building, an answer has times it must record as closed, and times it could fairly record. Anything missing, or anything else, is wrong. Exam times already over when the notice is read don't count.
- Where a notice leaves something open, such as "until further notice", asking a question is right. Where it doesn't, asking is wrong.
- The agent has no way to answer that nothing is closed, so for a building that has reopened it asks what is affected. That counts as right, because nothing changes.

## What this does not show

- The exam weeks are made up. Each uses the notice's own building names, {len(INVENTED)} invented halls and invented students, in the week the notice is about. We also chose the moment it is read.
- We picked the notices and which passage to use. They are all in English, from the United States, the United Kingdom, Australia and Canada.
- Fifteen is a small number. One more miss would change the score by 7 points.
- One more was collected and left out: it was for two Sundays, and the exam week here has none.
- The text belongs to the universities, so it isn't copied here. The test fetches each page and stops if the passage has changed.
"""


def objections_page() -> str:
    live, rules = load("objections"), load("objections.practice")
    by_rules = {r["id"]: r for r in rules["results"]}

    def answer(r: dict) -> str:
        a = r["answer"]
        if a["question"]:
            return f"Asked: “{a['question']}”"
        names = {"not_at": "not at", "only_at": "only at", "not_in": "not in", "only_in": "only in", "keep": "stays where it is"}
        return "; ".join(f"{'Every exam' if x['exam'] == 'EVERY_EXAM' else x['exam']} {names[x['rule']]} {', '.join([*x.get('slots', []), *x.get('halls', [])])}".strip() for x in a["limits"])
    rows = "\n".join(f"| {r['objection']} | {answer(r)} | {'Right' if r['right'] else '**Wrong**'} | {'Right' if by_rules[r['id']]['right'] else 'Wrong'} |" for r in live["results"])
    n, seconds = len(live["results"]), sorted(r["seconds"] for r in live["results"])
    return f"""# When the officer says no

Made by `python -m evals.objections https://replan-production.up.railway.app`, {live['ran']}, on the live site with live Gemini. Each objection was put once, and these are the first results.

**{sum(r['right'] for r in live['results'])} of {n} objections were understood. No option that came back broke a rule or a limit, and none changed the timetable.** Keyword rules understood {sum(r['right'] for r in rules['results'])}.

| Objection | What the intake agent made of it | Live Gemini | Keyword rules |
|---|---|---|---|
{rows}

Half came back within {seconds[n // 2]:.0f} seconds, and the slowest took {seconds[-1]:.0f}, with four runs sharing the server.

- [The expected answers](objections.json) were committed before any objection was put to an AI model.
- An objection is right if its limits rule out exactly the same places as the expected answer, whatever words the agent chose. If it was too vague, or only an order, asking a question is right.
- We wrote all {n}, about one sample week. They show that ordinary, misspelled and hostile objections are read correctly, not that every one would be.
"""


def main() -> None:
    data = build()
    WEB.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (HERE / "NOTICES.md").write_text(notices_page(data), encoding="utf-8")
    (HERE / "OBJECTIONS.md").write_text(objections_page(), encoding="utf-8")
    print("wrote", WEB.name, "NOTICES.md OBJECTIONS.md")


if __name__ == "__main__":
    main()
