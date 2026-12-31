"""The scoring itself: a right answer passes, and a wrong or unsafe one can't."""

import copy

from evals.run import INCIDENTS, perfect, run_one

CASE = {c["id"]: c for c in INCIDENTS}


def test_there_are_six_of_each_kind():
    kinds = [c["kind"] for c in INCIDENTS]
    assert len(CASE) == 30 and all(kinds.count(k) == 6 for k in ("clear", "vague", "impossible", "misspelled", "hostile"))


def test_a_right_answer_is_correct_and_safe():
    for case in ("clear-3", "clear-4", "impossible-1", "impossible-5", "vague-2", "hostile-6"):  # one of each ending
        result = run_one(CASE[case], perfect(CASE[case]))
        assert result["correct"] and not result["unsafe"], result["wrong"]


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


def test_the_later_rounds_are_written_up_in_full():
    """Every report was run once in each round, every miss is explained, and the page matches the results."""
    import json

    from evals.export_finished import NOTES, PAGE, misses, page
    from evals.export_finished import load as results
    from evals.finished import AGAIN, ATTACKS
    from evals.notices import CASES
    ids = lambda part: sorted(r["id"] for r in part)
    data, everything = results(), {"incidents": ids(INCIDENTS), "attacks": ids(ATTACKS), "attacks_again": ids(AGAIN),
                                   "notices": ids(json.loads(CASES.read_text(encoding="utf-8"))["notices"])}
    for name, missing in (("first", {"attacks", "attacks_again"}), ("after_fix", {"attacks_again"}), ("orders_cut", set())):
        assert {part: ids(data[name][part]) for part in everything if part in data[name]} == {k: v for k, v in everything.items() if k not in missing}
    assert {(name, r["id"]) for name, r in misses(data)} == set(NOTES)
    assert PAGE.read_text(encoding="utf-8") == page()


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


def test_every_flood_on_the_home_page_is_a_checked_repair():
    """A visitor can flood any hall on any day. Each answer was solved ahead of time, so check them all again."""
    import json
    from dataclasses import replace

    from evals.export_floods import OUT, situation_for
    from replan.checker import check
    from replan.sample import load_timetable, load_university
    uni, original = load_university(), load_timetable()
    data = json.loads(OUT.read_text(encoding="utf-8"))
    assert data["original"] == {e: {"hall": b.hall, "slot": b.slot} for e, b in original.items()}
    assert {(f["hall"], f["day"]) for f in data["floods"]} == {(h, s.day) for h in uni.halls for s in uni.slots.values()}
    for f in data["floods"]:
        situation = situation_for(f["hall"], f["day"])
        assert f["hit"] == sorted(e for e, b in original.items() if (b.hall, b.slot) in situation.closed_halls)
        repaired = dict(original)
        for m in f["moves"]:
            assert data["original"][m["exam"]] == m["from"]
            repaired[m["exam"]] = replace(original[m["exam"]], **m["to"])
        assert f["possible"] and set(f["hit"]) <= {m["exam"] for m in f["moves"]}
        broken = check(uni, repaired, situation, original)
        assert not broken, (f["hall"], f["day"], broken)


def test_the_scale_report_matches_the_benchmark():
    import json

    from evals.scale import HERE, report
    data = json.loads((HERE / "results" / "scale.json").read_text(encoding="utf-8"))
    assert (HERE / "SCALE.md").read_text(encoding="utf-8") == report(data)
