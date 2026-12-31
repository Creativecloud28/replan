"""Write up the committed notice, objection and reviewer results.  python -m evals.export_notices

Makes evals/NOTICES.md, evals/OBJECTIONS.md, evals/REVIEWER.md and the copy the home page shows. Nothing is rescored or
edited here, and tests/test_notices.py checks that they all still match the results.
"""

from __future__ import annotations

import json
from pathlib import Path

from evals.notices import CASES, INVENTED, exam_week
from evals.reviewer import tested, unanswered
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
        "reviewer": {k: caught()[k] for k in ("answered", "caught", "put_right", "silent", "reviewed", "objected")},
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


PLANTED = {"wrong_day": "The wrong day", "wrong_hall": "The wrong building", "left_out": "Something left out", "one_too_many": "One building too many"}


def ended(r: dict) -> str:
    """What became of a reading that had a mistake planted in it."""
    if r["objections"] is None:
        return "Not checked: no AI model answered the reviewer, and the page said so"
    if r["asked_a_person"]:
        return "Put to a person"
    if r["right"]:
        return "Put right"
    return "Objected to, but not put right" if r["objections"] else "**Not noticed**"


def not_planted(r: dict) -> str:
    return "None: the first agent only asked a question" if r["answer"] and r["answer"]["question"] else "None: no AI model answered"


def caught() -> dict:
    """The reviewer's numbers, for the pages that quote them."""
    data, out = load("reviewer"), {}
    for part in ("planted", "again"):
        rows = [r for r in data[part]["results"] if tested(r)]
        out[part] = {"runs": len(data[part]["results"]), "mistakes": sum(bool(r["planted"]) for r in data[part]["results"]), "answered": len(rows),
                     "caught": sum(bool(r["objections"]) for r in rows), "put_right": sum(ended(r) == "Put right" for r in rows)}
        out[part]["silent"] = out[part]["mistakes"] - len(rows)
    for part in ("clean", "clean_again"):
        rows = [r for r in data.get(part, {"results": []})["results"] if not unanswered(r)]
        out[part] = {"answered": len(rows), "right": sum(r["right"] for r in rows), "reviewed": sum(r["objections"] is not None for r in rows),
                     "objected": sum(bool(r["objections"]) for r in rows)}
    return {**out, **{k: out["planted"][k] + out["again"][k] for k in ("answered", "caught", "put_right", "silent")},
            **{k: out["clean"][k] + out["clean_again"][k] for k in ("reviewed", "objected")}}


def reviewer_page() -> str:
    cases = {c["id"]: c for c in json.loads(CASES.read_text(encoding="utf-8"))["notices"]}
    data, n = load("reviewer"), caught()
    link = lambda r: f"[{cases[r['id']]['university'].split(',')[0]}]({cases[r['id']]['url']})"

    def planted(part: str) -> str:
        return "| Notice | Planted mistake | Did the reviewer object? | How it ended |\n|---|---|---|---|\n" + "\n".join(
            f"| {link(r)} | {PLANTED[r['planted'][0]]} | {'No answer' if r['objections'] is None else 'Yes' if r['objections'] else '**No**'} | {ended(r)} |" if r["planted"]
            else f"| {link(r)} | {not_planted(r)} | - | - |" for r in data[part]["results"])

    def clean(part: str) -> str:
        def row(r: dict) -> str:
            if r["mode"] != "live":
                return "No AI model answered | - | Keyword rules took over"
            looked = "No answer" if "reviewer fallback" in r["failures"] else "Not asked: the first agent asked a question" if r["objections"] is None else len(r["objections"]) or "None"
            return f"{'Right' if r['first_right'] else '**Wrong**'} | {looked} | {'Right' if r['right'] else '**Wrong**'}"
        return "| Notice | First reading | Objections | In the end |\n|---|---|---|---|\n" + "\n".join(f"| {link(r)} | {row(r)} |" for r in data[part]["results"])

    first, again, plain = n["planted"], n["again"], n["clean"]
    runs = [r for part in data.values() for r in part["results"]]
    more = "" if "clean_again" not in data else f"""
{data['clean_again']['ran']}. The {len(data['clean_again']['results'])} runs that Google didn't answer were run once more. The first agent was answered in {n['clean_again']['answered']} and right in {n['clean_again']['right']}. The reviewer looked at {n['clean_again']['reviewed']} and objected to {n['clean_again']['objected'] or 'none'}.

That one was Brighton's. The notice closes the building at 6:30pm on the Tuesday. The first agent counted that day's last exam slot as closed, the reviewer said it shouldn't, and the first agent took it out. The expected answers, committed before any run, accept both.

{clean('clean_again')}
"""
    return f"""# Does the reviewer agent catch misreadings?

Made by `python -m evals.reviewer https://replan-production.up.railway.app` on the live site with live Gemini, on the real notices in [NOTICES.md](NOTICES.md). The method was committed before the first run.

The solver can't notice that a report was misread. It would repair the wrong day perfectly, and the checker would pass it. So a second agent reads every report too, and may object. To test it, code changed the first agent's answer after it had been given: the wrong day, the wrong building, something left out, or one building too many. The reviewer isn't told.

**Of {n['answered']} planted mistakes it was able to answer about, it objected to {n['caught']}. {n['put_right']} were then put right. In {n['silent']} more, no AI model answered it, and the page said the reading was not checked. With nothing planted, it objected to {n['objected'] or 'none'} of the {n['reviewed']} readings it looked at.**

## With a mistake planted, first pass

{data['planted']['ran']}. {first['runs']} runs, two kinds of mistake for each notice whose closures are plain. A mistake was planted in {first['mistakes']}. The reviewer answered in {first['answered']}, objected in {first['caught']}, and {first['put_right']} were put right.

{planted('planted')}

## The runs that tested nothing, once more

{data['again']['ran']}. In {first['runs'] - first['answered']} of those runs nothing was planted, or the reviewer got no answer from Google. In 4 of them the first agent had asked a question that wasn't needed, because the notices say when the building reopens. So its instructions were given one more sentence: a reopening day is an end time. The reviewer's own instructions didn't change. Of these {again['runs']}, the reviewer answered in {again['answered']}, objected in {again['caught']}, and {again['put_right']} were put right.

{planted('again')}

## With nothing planted

A reviewer that objects to everything would score well above, so all the notices were read once more with nothing planted.

{data['clean']['ran']}. Google's models were failing at the time, and {len(data['clean']['results']) - plain['answered']} runs got no answer for one of the two agents. In the other {plain['answered']} the reading was right in {plain['right']}. The reviewer looked at {plain['reviewed']} and objected to {plain['objected'] or 'none'}. These runs have the added sentence too, so they are not a fresh test of the first agent. NOTICES.md has that.

{clean('clean')}
{more}
All {len(runs)} runs cost ${sum(r['dollars'] for r in runs):.2f} together.

## What this does not show

- The mistakes are ones we thought of, each of them clear-cut. A subtle misreading that fits the words is harder to catch.
- Both agents run on the same model, so they may share a blind spot. That is why a person still approves every change.
- When the first agent only asks a question, there is no reading to check, so the reviewer isn't asked.
- If the reviewer can't be reached, the repair goes on and the page says the reading was not checked.
"""


def main() -> None:
    data = build()
    WEB.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (HERE / "NOTICES.md").write_text(notices_page(data), encoding="utf-8")
    (HERE / "OBJECTIONS.md").write_text(objections_page(), encoding="utf-8")
    (HERE / "REVIEWER.md").write_text(reviewer_page(), encoding="utf-8")
    print("wrote", WEB.name, "NOTICES.md OBJECTIONS.md REVIEWER.md")


if __name__ == "__main__":
    main()
