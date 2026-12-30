"""The OpenAI provider: the same checks, retries, tools and spend tracking as Gemini, on a fake API."""

import json

import httpx
import pytest
from pydantic import BaseModel

from replan import llm as llm_module
from replan.llm import NoModel, OpenAIChat, Tool, live_llm, live_llms, provider


class Answer(BaseModel):
    hall: str
    slots: list[str]


class Lookup(BaseModel):
    name: str


def reply(content=None, calls=None, finish="stop", model="gpt-5-mini"):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = [{"id": f"call{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                                 for n, (name, args) in enumerate(calls)]
        finish = "tool_calls"
    return httpx.Response(200, json={
        "id": "x", "model": model, "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 300, "prompt_tokens_details": {"cached_tokens": 200},
                  "completion_tokens_details": {"reasoning_tokens": 100}}})


class FakeOpenAI:
    """Plays back the replies it is given and records every request."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request):
        self.requests.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer test-key"
        return self.replies.pop(0)

    def llm(self, models=("gpt-5-mini", "gpt-4.1-mini")):
        return OpenAIChat(httpx.Client(transport=httpx.MockTransport(self)), models=models, key="test-key")


GOOD = json.dumps({"hall": "GREAT", "slots": ["Wed-1"]})


def test_a_valid_answer_comes_back_with_its_cost():
    fake = FakeOpenAI(reply(GOOD))
    answer, trace = fake.llm().ask("intake", "You are the intake agent.", {"report": "flood"}, Answer)
    assert answer == Answer(hall="GREAT", slots=["Wed-1"])
    call = next(e for e in trace if e["event"] == "call")
    # 800 new input tokens, 200 cached, 300 output including reasoning, at gpt-5-mini prices.
    assert call["model"] == "gpt-5-mini" and call["thinking_tokens"] == 100 and call["output_tokens"] == 200
    assert call["dollars"] == pytest.approx((800 * 0.25 + 200 * 0.025 + 300 * 2.00) / 1e6)
    sent = fake.requests[0]
    assert sent["response_format"] == {"type": "json_object"} and sent["store"] is False
    assert sent["reasoning_effort"] == "medium"
    assert '"hall"' in sent["messages"][0]["content"]  # the schema is in the instructions
    assert json.loads(sent["messages"][1]["content"]) == {"report": "flood"}


def test_a_broken_answer_is_rejected_and_asked_for_again():
    fake = FakeOpenAI(reply("not json"), reply(GOOD))
    answer, trace = fake.llm().ask("intake", "Read it.", {}, Answer)
    assert answer.hall == "GREAT"
    assert [e["event"] for e in trace].count("rejected") == 1
    retry = fake.requests[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": "not json"} and "rejected" in retry[-1]["content"]


def test_tools_are_called_and_their_results_sent_back():
    seen = []
    tool = Tool("lookup", "Find a hall.", Lookup, lambda x: seen.append(x.name) or {"found": x.name})
    fake = FakeOpenAI(reply(calls=[("lookup", {"name": "Great Hall"})]), reply(GOOD))
    answer, _trace = fake.llm().ask("negotiator", "Use the tool.", {}, Answer, tools=[tool])
    assert seen == ["Great Hall"] and answer.hall == "GREAT"
    messages = fake.requests[1]["messages"]
    assert messages[-2]["tool_calls"][0]["function"]["name"] == "lookup"
    assert messages[-1] == {"role": "tool", "tool_call_id": "call0", "content": json.dumps({"found": "Great Hall"})}
    assert fake.requests[0]["tools"][0]["function"]["name"] == "lookup"


def test_a_busy_model_hands_over_to_the_next():
    fake = FakeOpenAI(httpx.Response(429, json={"error": {"message": "rate limited"}}), reply(GOOD, model="gpt-4.1-mini"))
    answer, trace = fake.llm().ask("intake", "Read it.", {}, Answer)
    assert answer.hall == "GREAT"
    assert [e["event"] for e in trace][:2] == ["model_failed", "call"]
    assert "reasoning_effort" not in fake.requests[1]  # gpt-4.1-mini is not a reasoning model


def test_a_rejected_key_stops_cleanly():
    fake = FakeOpenAI(httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(NoModel):
        fake.llm().ask("intake", "Read it.", {}, Answer)


def test_no_key_means_no_model():
    with pytest.raises(NoModel, match="OPENAI_API_KEY"):
        OpenAIChat(key="").ask("intake", "Read it.", {}, Answer)


def test_an_unknown_model_counts_at_a_high_price_so_the_daily_limit_holds():
    fake = FakeOpenAI(reply(GOOD, model="gpt-9"))
    _, trace = fake.llm(models=("gpt-9",)).ask("intake", "Read it.", {}, Answer)
    call = next(e for e in trace if e["event"] == "call")
    assert call["dollars"] >= (1000 * 5.00 + 300 * 20.00) / 1e6 - 1e-9


def test_the_provider_is_chosen_from_the_environment(monkeypatch):
    for name in ("REPLAN_PROVIDER", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENAI_MODELS"):
        monkeypatch.delenv(name, raising=False)
    assert provider() == "gemini"
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    assert provider() == "openai" and isinstance(live_llm(), OpenAIChat)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert provider() == "gemini"
    monkeypatch.setenv("REPLAN_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODELS", "gpt-5-nano, gpt-5-mini")
    chosen = live_llm()
    assert isinstance(chosen, OpenAIChat) and chosen._models == ("gpt-5-nano", "gpt-5-mini") and chosen.NAME == "OpenAI"
    assert llm_module.OPENAI_PRICES["gpt-5-nano"][0] < llm_module.OPENAI_PRICES["gpt-5-mini"][0]


# --- a whole run on OpenAI ---------------------------------------------------------------------

class ScriptedOpenAI:
    """Answers each agent from a script, like the Gemini fake in test_agents.py, but in OpenAI's format."""

    def __init__(self, **script):
        self.script = {agent: list(replies) for agent, replies in script.items()}

    def __call__(self, request):
        body = json.loads(request.content)
        agent = body["messages"][0]["content"].split(" agent", 1)[0].rsplit(" ", 1)[-1]
        planned = {"problems": []} if agent == "reviewer" else self.script[agent].pop(0)
        if callable(planned):
            planned = planned(json.loads(body["messages"][1]["content"]))
        if isinstance(planned, tuple):
            return reply(calls=list(planned))
        return reply(json.dumps(planned))


def test_a_whole_impossible_case_runs_on_openai(tmp_path):
    import sqlite3

    from langgraph.checkpoint.sqlite import SqliteSaver

    from replan.checker import check
    from replan.models import NO_SATURDAY, ONE_DAY_NOTICE
    from replan.store import TimetableStore
    from replan.workflow import Runner
    from tests.test_agents import (
        COMPARE,
        IMPACT_A,
        PROPOSE_SATURDAY,
        REPORT,
        SIMULATE_BOTH,
        closure,
        tiny,
    )

    def notices(data):
        return {"notices": [{"exam": c["exam"], "message": f"Now {c['new_time']} in {c['new_hall']}."} for c in data["changes"]]}

    fake = ScriptedOpenAI(intake=[closure()], impact=[IMPACT_A], negotiator=[SIMULATE_BOTH, PROPOSE_SATURDAY], explainer=[COMPARE, notices])
    uni, original = tiny()
    db = sqlite3.connect(tmp_path / "runs.db", check_same_thread=False)
    store = TimetableStore(tmp_path / "timetable.db", original)
    llm = OpenAIChat(httpx.Client(transport=httpx.MockTransport(fake)), key="test-key")
    run = Runner(uni, store, llm, SqliteSaver(db))
    try:
        view = run.start("r1", REPORT, 0)
        assert view["waiting"]["type"] == "tradeoff" and view["waiting"]["relax"] == [NO_SATURDAY]
        assert sorted(c["relax"] for c in view["waiting"]["choices"]) == [[NO_SATURDAY], [ONE_DAY_NOTICE]]
        view = run.answer("r1", {"approve": True, "relax": [NO_SATURDAY]})
        view = run.answer("r1", {"approve": True, "option": 1})
        assert view["state"]["status"] == "applied"
        now = store.current()
        assert now.timetable["A"].slot.startswith("Sat")
        assert check(uni, now.timetable, now.situation, original, now.relaxed) == []
        calls = [e for e in view["state"].get("trace", []) if e["event"] == "call"]
        assert len(calls) >= 5 and all(e["model"] == "gpt-5-mini" for e in calls)
    finally:
        db.close()


@pytest.mark.parametrize("status, error, said", [
    (401, {"message": "Incorrect API key provided: sk-proj-abc123****wxyz.", "type": "invalid_request_error", "code": "invalid_api_key"}, "invalid_api_key"),
    (429, {"message": "You exceeded your current quota.", "type": "insufficient_quota", "code": "insufficient_quota"}, "insufficient_quota"),
])
def test_when_openai_refuses_the_page_says_why_without_the_key(tmp_path, status, error, said):
    import os

    from fastapi.testclient import TestClient

    from replan.practice import practice_llm
    from replan.server import create_app
    from replan.storage import open_storage
    from tests.test_server import start
    from tests.test_usage import Site

    site = Site(tmp_path)
    llm = OpenAIChat(httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status, json={"error": error}))), key="test-key")
    db, saver = open_storage(tmp_path, os.environ.get("TEST_DATABASE_URL"))
    page = TestClient(create_app(db, saver, llm, "live", practice_llm(delay=0), site.meter))
    assert page.get("/api/state").json()["provider"] == "OpenAI"
    run = start(page, "Vague report")
    switched = next(e for e in run["events"] if e["event"] == "switched")
    assert said in switched["why"] and "abc123" not in json.dumps(run["events"])
    assert run["ai"] == {**run["ai"], "mode": "practice", "why": "outage"}


def test_a_second_key_adds_a_backup_provider(monkeypatch):
    monkeypatch.setenv("REPLAN_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert [x.NAME for x in live_llms()] == ["OpenAI"]
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert [x.NAME for x in live_llms()] == ["OpenAI", "Gemini"]
    monkeypatch.setenv("REPLAN_PROVIDER", "gemini")
    assert [x.NAME for x in live_llms()] == ["Gemini", "OpenAI"]
