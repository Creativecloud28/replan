"""Practice mode: simple keyword rules answer in place of Gemini. No AI, key or quota.

The replies travel through the real Gemini SDK and the same validation as live ones, so
everything except the model's judgement is exercised. The interface always labels it.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date

import httpx
from google import genai
from google.genai import types

from .agents import exam_called
from .llm import Gemini

DAYS = {"Mon": "monday", "Tue": "tuesday", "Wed": "wednesday", "Thu": "thursday", "Fri": "friday", "Sat": "saturday"}


def _dates(said: str, slots: list[dict]) -> set[str]:
    """The dates a text names. Over several weeks, a weekday alone means all of its dates."""
    weekdays = {s["date"] for s in slots if DAYS.get(s["day"], "?") in said}
    every = {s["date"]: date.fromisoformat(s["date"]) for s in slots}
    if len(every) == len({s["day"] for s in slots}):
        return weekdays
    return {iso for iso, d in every.items()
            if re.search(rf"\b{d.day}(st|nd|rd|th)?( of)? {d:%b}|\b{d:%b}[a-z]* {d.day}(?!\d)|\b{d.day}(st|nd|rd|th)\b".lower(), said)} or weekdays


def _named(said: str, things: list[dict], short=lambda name: "") -> list[dict]:
    """Longest name first, so "Great Hall 2" isn't also read as "Great Hall". A short form only counts if one thing has it."""
    left, found, shorts = said, [], [short(t["name"]) for t in things]
    for t in sorted(things, key=lambda t: -len(t["name"])):
        for name in (t["name"].lower(), short(t["name"])):
            if name and (name == t["name"].lower() or shorts.count(name) == 1) and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", left):
                left = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "…", left)
                found.append(t)
                break
    return sorted(found, key=things.index)


def _objection(data: dict) -> dict:
    said = data["objection"].lower()
    exams = [e["id"] for e in _named(said, [{**e, "name": e["title"]} for e in data["exams"]])]
    if not exams and re.search(r"\b(anything|nothing|any exam|no exams?|everything|every exam)\b", said):
        exams = ["EVERY_EXAM"]
    dates = _dates(said, data["slots"])
    slots = [s["id"] for s in data["slots"] if s["date"] in dates]
    halls = [h["id"] for h in _named(said, data["halls"])]
    stays = exams and "EVERY_EXAM" not in exams and re.search(r"\b(stays?|keep|leave)\b", said)
    if not exams or not (slots or halls or stays):
        return {"limits": [], "question": "Which exam do you mean, and which day or hall is wrong for it?"}
    word = "only" if re.search(r"\bonly\b", said) else "not"
    rules = [(f"{word}_at", slots, [])] * bool(slots) + [(f"{word}_in", [], halls)] * bool(halls) or [("keep", [], [])]
    return {"question": None, "limits": [
        {"exam": e, "rule": rule, "slots": at, "halls": where, "quote": data["objection"]}
        for e in exams for rule, at, where in rules]}


def _intake(data: dict) -> dict:
    if "objection" in data:
        return _objection(data)
    texts = [data["report"]] + [c["answer"] for c in data["clarifications"]]
    said = " ".join(texts).lower()
    dates = _dates(said, data["slots"])
    if not dates and re.search(r"\b(today|this morning|now)\b", said):
        dates = {s["date"] for s in data["slots"] if s["id"] == data["current_slot"]}
    slots = [s for s in data["slots"] if s["date"] in dates]
    if re.search(r"\b0?9(:00)? ?(am)?\b", said) and "all day" not in said:
        slots = [s for s in slots if s["start"] == "09:00"]
    ids = [s["id"] for s in slots]

    def quote(name: str) -> str:
        return next(s for t in texts for s in re.split(r"(?<=[.!?])\s+(?=[A-Z][a-z])", t) if name in s.lower())

    halls = _named(said, data["halls"])
    people = _named(said, data["invigilators"], lambda name: name.split()[-1].lower())
    question = None
    if not halls and not people:
        question = "Which hall is closed, or who is away?"
    elif not ids:
        question = "Which day is affected?"
    elif len(dates) > len({s["day"] for s in slots}):  # the same weekday in two weeks
        question = "Which date is that? There is more than one in the exam period."
    if question:
        return {"closures": [], "absences": [], "question": question}
    return {
        "closures": [{"hall": h["id"], "slots": ids, "quote": quote(h["name"].lower())} for h in halls],
        "absences": [{"invigilator": p["id"], "slots": ids, "quote": quote(p["name"].split()[-1].lower())} for p in people],
        "question": None,
    }


def _reviewer(data: dict) -> dict:
    """The same keyword rules, so they only ever object to a mistake that a failure test planted."""
    mine, theirs = _intake({k: v for k, v in data.items() if k != "recorded"}), data["recorded"]
    if mine["question"]:
        return {"problems": []}
    pairs = lambda r: [(c["hall"], s) for c in r["closures"] for s in c["slots"]] + [(a["invigilator"], s) for a in r["absences"] for s in a["slots"]]
    ids = [s["id"] for s in data["slots"]]
    now = ids.index(data["current_slot"]) if data["current_slot"] in ids else len(ids)
    quote = [*mine["closures"], *mine["absences"]][0]["quote"]
    problems = []
    for problem, some, others, why in (("not_recorded", pairs(mine), pairs(theirs), "The report names this and it isn't recorded."),
                                       ("not_reported", pairs(theirs), pairs(mine), "This is recorded, but the report doesn't say it.")):
        about: dict[str, list[str]] = {}
        for who, slot in some:
            if (who, slot) not in others and ids.index(slot) >= now:
                about.setdefault(who, []).append(slot)
        problems += [{"problem": problem, "about": who, "slots": slots, "quote": quote, "why": why} for who, slots in about.items()]
    return {"problems": problems}


def _impact(data: dict) -> dict:
    exams = sorted(data["affected_exams"], key=lambda e: (e["slots_from_now"], -e["students"]))
    students = data["distinct_students"]
    return {
        "severity": "high" if students >= 200 else "medium" if students >= 60 else "low",
        "summary": f"Exams affected: {len(exams)}. Students affected: {students}. {exams[0]['exam']} comes first.",
        "priority": [e["exam"] for e in exams],
    }


def _negotiator(data: dict, history: list[dict]):
    rules = data["single_rules_that_would_fix_it"] or [data["conflicting_rules"]]
    choices = [[r] if isinstance(r, str) else r for r in rules]
    results = [s for s in history if s["type"] == "function_result"]
    if not results:
        return [("simulate_relaxation", {"rules": c}) for c in choices]
    return {
        "relax": choices[0],
        "reason": "This was tested by the solver and makes a valid timetable possible.",
        "downside": "The students in the moved exams have to change their plans.",
    }


def _explainer(data: dict) -> dict:
    if "changes" in data:
        return {"notices": [
            {"exam": c["exam"], "message": f"Your {exam_called(c)} will be held on {c['new_time']} in "
             f"{c['new_hall']}. Before this change it was on {c['old_time']} in {c['old_hall']}."}
            for c in data["changes"]]}
    first = data["options"][0]
    return {
        "summary": f"Valid repairs found: {len(data['options'])}. Option 1 gives {first['students_with_new_time']} "
                   f"students a new time, {first['students_with_an_exam_moved_earlier']} of them earlier.",
        "recommended_option": 1,
        "reason": "The solver ranks it as the least disruptive.",
    }


def interaction(body: dict) -> dict:
    """The reply to one request, in the shape Gemini uses."""
    agent = re.match(r"You are the (\w+) agent", body["system_instruction"])[1]
    data = json.loads(body["input"][0]["content"][0]["text"])
    reply = _negotiator(data, body["input"]) if agent == "negotiator" else {
        "intake": _intake, "reviewer": _reviewer, "impact": _impact, "explainer": _explainer}[agent](data)
    if isinstance(reply, list):
        status = "requires_action"
        steps = [{"type": "function_call", "id": f"c{n}", "name": name, "arguments": args}
                 for n, (name, args) in enumerate(reply)]
    else:
        status = "completed"
        steps = [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(reply)}]}]
    when = "2026-12-29T00:00:00Z"
    return {"id": "practice", "object": "interaction", "status": status, "model": body["model"],
            "created": when, "updated": when, "steps": steps}


def practice_llm(delay: float = 0.7) -> Gemini:
    def handler(request: httpx.Request) -> httpx.Response:
        time.sleep(delay)
        return httpx.Response(200, json=interaction(json.loads(request.content)))

    # Named so that no trace can be mistaken for Gemini's.
    return Gemini(models=("practice", "practice-backup"), client=genai.Client(api_key="practice", http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(handler)),
        retry_options=types.HttpRetryOptions(attempts=1))))
