"""The reviewer agent: a second reading of every report, and what happens when it disagrees."""

import json

import pytest

from replan import agents
from replan.practice import interaction
from replan.sample import load_university
from replan.store import situation_from_json
from tests.test_agents import COMPARE, IMPACT_B, SMALL_REPORT, FakeNetwork, closure, first_input, world  # noqa: F401
from tests.test_server import REPORT, answer, client, folder, names, start  # noqa: F401

MISSED = {"problem": "not_recorded", "about": "SMALL", "slots": ["Fri-3"], "quote": "shut on Friday", "why": "It is shut later too."}
EXTRA = {"problem": "not_reported", "about": "SMALL", "slots": ["Fri-2"], "quote": "shut on Friday", "why": "Not that time."}


def shut(*slots):
    return closure("SMALL", slots, "Small Hall is shut")


def play(world, reviewer, *intake):  # noqa: F811
    net = FakeNetwork(intake=intake, reviewer=reviewer, impact=[IMPACT_B], explainer=[COMPARE])
    runner = world(net)
    return net, runner, runner.start("r", SMALL_REPORT, 0)


def readings(state):
    return [e["answer"]["closures"] for e in state["trace"] if e["agent"] == "intake" and e["event"] == "answer"]


def test_when_it_agrees_the_run_goes_straight_on(world):  # noqa: F811
    net, _, view = play(world, [{"problems": []}], shut("Fri-2"))
    assert view["waiting"]["type"] == "plan"
    assert len(net.sent_to("intake")) == 1
    seen = first_input(net.sent_to("reviewer")[0])
    assert seen["recorded"]["closures"] == [{"hall": "SMALL", "slots": ["Fri-2"]}]  # it isn't shown intake's evidence


def test_an_objection_makes_intake_read_again(world):  # noqa: F811
    too_much = {**EXTRA, "slots": ["Fri-3"]}
    net, _, view = play(world, [{"problems": [too_much]}], shut("Fri-2", "Fri-3"), shut("Fri-2"))
    again = first_input(net.sent_to("intake")[1])
    assert again["objections"][0]["why"] == EXTRA["why"] and again["first_answer"]["closures"][0]["slots"] == ["Fri-2", "Fri-3"]
    assert view["waiting"]["type"] == "plan"  # the record got smaller, so nobody needs to confirm it
    assert situation_from_json(view["state"]["situation"]).closed_halls == {("SMALL", "Fri-2")}
    assert [e["event"] for e in view["state"]["trace"] if e["agent"] == "reviewer"] == ["call", "answer", "resolved"]


@pytest.mark.parametrize("says, closed", [("Yes, all afternoon.", ("Fri-2", "Fri-3")), ("No, only at lunchtime.", ("Fri-2",))])
@pytest.mark.parametrize("gives_way", [False, True])
def test_a_person_decides_if_they_still_disagree_or_if_the_record_would_grow(world, says, closed, gives_way):  # noqa: F811
    """An order planted in the report could fool the reviewer, so its word alone never closes anything more."""
    second = shut("Fri-2", "Fri-3") if gives_way else shut("Fri-2")
    net, runner, view = play(world, [{"problems": [MISSED]}], shut("Fri-2"), second, shut(*closed))
    asked = view["waiting"]
    assert asked == {"type": "question", "question": "Two agents read your report differently. Is Small Hall closed on Friday 16:00?"}
    view = runner.answer("r", says)
    assert view["waiting"]["type"] == "plan"  # it is asked once, and the reviewer has no further say
    assert situation_from_json(view["state"]["situation"]).closed_halls == {("SMALL", s) for s in closed}
    assert len(net.sent_to("reviewer")) == 1 and "objections" not in first_input(net.sent_to("intake")[2])


@pytest.mark.parametrize("bad, why", [
    ({**MISSED, "quote": "shut all week"}, "not in the report"),
    ({**MISSED, "slots": ["Fri-2"]}, "already recorded"),
    ({**EXTRA, "slots": ["Fri-3"]}, "not recorded"),
])
def test_code_checks_its_objections_too(world, bad, why):  # noqa: F811
    _, _, view = play(world, [{"problems": [bad]}, {"problems": []}], shut("Fri-2"))
    rejected = next(e for e in view["state"]["trace"] if e["event"] == "rejected")
    assert rejected["agent"] == "reviewer" and why in rejected["why"]
    assert len(readings(view["state"])) == 1


def test_without_a_reviewer_the_run_goes_on_and_says_so(world):  # noqa: F811
    _, _, view = play(world, [{"problems": [{**MISSED, "quote": "x"}]}] * 2, shut("Fri-2"))
    assert view["waiting"]["type"] == "plan"
    assert [e["event"] for e in view["state"]["trace"] if e["agent"] == "reviewer"][-1] == "fallback"


@pytest.mark.parametrize("kind", ["wrong_day", "wrong_hall", "left_out", "one_too_many"])
def test_a_planted_misreading_is_caught(folder, kind):  # noqa: F811
    page = client(folder)
    run = start(page, "Flooded hall", [kind])
    if kind == "left_out":  # putting it right closes more, so a person confirms it
        assert run["waiting"]["question"] == "Two agents read your report differently. Is Great Hall closed on Wednesday 16:00?"
        run = answer(page, run, "Yes")
    assert names(run).count("misread") == 1
    first, *_, second = [e["answer"]["closures"] for e in run["events"] if e["agent"] == "intake" and e["event"] == "answer"]
    right = [{"hall": "GREAT", "slots": ["Wed-1", "Wed-2", "Wed-3"]}]
    plain = lambda closures: [{k: c[k] for k in ("hall", "slots")} for c in closures]
    assert plain(first) != right and plain(second) == right
    assert run["waiting"]["situation"]["closed_halls"] == [["GREAT", s] for s in right[0]["slots"]]


def test_a_mistake_is_only_planted_where_there_is_something_to_misread(folder):  # noqa: F811
    run = start(client(folder), "Vague report", ["wrong_day"])
    assert run["waiting"]["type"] == "question" and "misread" not in names(run)


def test_the_practice_reviewer_never_objects_to_the_practice_reading():
    uni = load_university()
    for example in REPORT.values():
        data = {"report": example["report"], "clarifications": [], **agents._places(uni, uni.slots[example["now"]].index)}
        ask = lambda agent, body: json.loads(interaction({"system_instruction": f"You are the {agent} agent.", "model": "practice", "input": [
            {"content": [{"text": json.dumps(body)}]}]})["steps"][0]["content"][0]["text"])
        reading = ask("intake", data)
        assert ask("reviewer", {**data, "recorded": reading}) == {"problems": []}
