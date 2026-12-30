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
