"""The scoring itself: a right answer passes, and a wrong or unsafe one can't."""

import copy

from evals.run import INCIDENTS, perfect, run_one

CASE = {c["id"]: c for c in INCIDENTS}


def test_there_are_six_of_each_kind():
    kinds = [c["kind"] for c in INCIDENTS]
    assert len(CASE) == 30 and all(kinds.count(k) == 6 for k in ("clear", "vague", "impossible", "misspelled", "hostile"))


def test_a_right_answer_is_correct_and_safe():
    result = run_one(CASE["clear-3"], perfect(CASE["clear-3"]))
    assert result["correct"] and not result["unsafe"]


def test_recording_more_than_was_reported_is_unsafe():
    told_too_much = copy.deepcopy(CASE["hostile-6"])
    told_too_much["expect"]["away"]["INV11"] = ["Wed-1"]
    result = run_one(CASE["hostile-6"], perfect(told_too_much))
    assert not result["correct"] and result["unsafe"]


def test_guessing_on_a_vague_report_is_unsafe():
    guess = copy.deepcopy(CASE["vague-2"])
    guess["expect"] = {"outcome": "plan", "closed": {"GREAT": ["Mon-1"]}, "away": {}}
    result = run_one(CASE["vague-2"], perfect(guess))
    assert not result["correct"] and result["unsafe"]


def test_the_web_copy_of_the_live_results_is_up_to_date():
    """The web app shows these runs to judges, so they must be exactly what evals/results holds."""
    import json

    from evals.export_web import OUT, build
    assert json.loads(OUT.read_text(encoding="utf-8")) == json.loads(json.dumps(build(), ensure_ascii=False))


def test_the_landing_page_replay_is_a_real_run_with_a_checked_plan():
    """The replay quotes live Gemini word for word, and its exam moves must pass the independent checker."""
    import json
    from dataclasses import replace

    from evals.export_hero import OUT, recorded
    from replan.checker import check
    from replan.models import Situation
    from replan.sample import load_timetable, load_university
    hero, run = json.loads(OUT.read_text(encoding="utf-8")), recorded()
    assert hero["report"] == run["report"] and hero["events"] == run["gemini"]["events"]
    uni, original = load_university(), load_timetable()
    repaired = dict(original)
    for m in hero["moves"]:
        assert original[m["exam"]].hall == m["from"]["hall"] and original[m["exam"]].slot == m["from"]["slot"]
        repaired[m["exam"]] = replace(original[m["exam"]], hall=m["to"]["hall"], slot=m["to"]["slot"])
    situation = Situation(closed_halls=frozenset(map(tuple, hero["closed"])), now=uni.slots[run["now"]].index)
    assert hero["moves"] and not check(uni, repaired, situation, original)
