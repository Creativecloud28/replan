"""Limits on AI use, and the switch to practice mode. The "live" model here is a stand-in."""

import json
import os
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

from replan.llm import MODELS, PRICES, Gemini, _count
from replan.practice import interaction, practice_llm
from replan.server import create_app
from replan.storage import open_storage
from replan.usage import Limits, Meter

from test_server import answer, start, wait

USAGE = {"total_input_tokens": 1000, "total_output_tokens": 100, "total_thought_tokens": 300,
         "total_cached_tokens": 0, "total_tool_use_tokens": 0, "total_tokens": 1400}
ONE_CALL = (1000 * 0.30 + 400 * 2.50) / 1e6  # on gemini-3.5-flash-lite


class FakeGemini:
    """Answers like Gemini, with token counts, until `down` is set."""

    def __init__(self):
        self.down, self.calls = False, 0

    def llm(self):
        def handler(request):
            if self.down:
                return httpx.Response(429, json={"error": {"message": "spending cap", "code": "too_many_requests"}})
            self.calls += 1
            return httpx.Response(200, json={**interaction(json.loads(request.content)), "usage": USAGE})

        return Gemini(genai.Client(api_key="x", http_options=types.HttpOptions(
            httpx_client=httpx.Client(transport=httpx.MockTransport(handler)),
            retry_options=types.HttpRetryOptions(attempts=1))))


class Site:
    """A live server whose 'day' is its own, so tests sharing a database don't share spending."""

    def __init__(self, folder, **limits):
        self.folder, self.limits, self.day = folder, Limits(**limits), uuid.uuid4().hex
        self.gemini = FakeGemini()
        self.boot()

    def boot(self):
        db, saver = open_storage(self.folder, os.environ.get("TEST_DATABASE_URL"))
        self.meter = Meter(db, self.limits, today=lambda: self.day)
        self.app = create_app(db, saver, self.gemini.llm(), "live", practice_llm(delay=0), self.meter)

    def visitor(self, address="1.1.1.1", cookies=None):
        page = TestClient(self.app, headers={"X-Real-IP": address}, cookies=cookies)
        page.get("/api/state")
        return page


def ai(page):
    return page.get("/api/state").json()["ai"]


def models(run):
    return {e["model"] for e in run["events"] if e["event"] == "call"}


def test_every_billed_token_is_counted():
    usage = type("U", (), USAGE)
    assert set(MODELS) <= set(PRICES)
    count = _count(MODELS[0], usage)
    assert count["thinking_tokens"] == 300 and count["dollars"] == pytest.approx(ONE_CALL)
    cached = type("U", (), {**USAGE, "total_cached_tokens": 1000})
    assert _count("gemini-helium", cached)["dollars"] == pytest.approx((1000 * 0.075 + 400 * 7.50) / 1e6)
    assert _count("gemini-helium", None) == {}


def test_live_run_reports_its_cost_and_uses_one_run(tmp_path):
    page = Site(tmp_path).visitor()
    assert ai(page) == {"mode": "live", "why": None, "left": 15, "of": 15}
    run = start(page, "Flooded hall")
    assert run["ai"] == {"mode": "live", "why": None} and models(run) == {MODELS[0]}
    assert run["dollars"] == pytest.approx(ONE_CALL * len([e for e in run["events"] if e["event"] == "call"]))
    assert ai(page)["left"] == 14
    done = answer(page, run, {"approve": True, "option": 1})
    assert done["status"] == "applied" and done["dollars"] > run["dollars"]
    assert ai(page)["left"] == 14  # answering isn't a new run


def test_visitor_limit_switches_to_practice_without_an_error(tmp_path):
    site = Site(tmp_path, runs_per_visitor=1)
    page = site.visitor()
    start(page, "Vague report")
    assert ai(page) == {"mode": "practice", "why": "visitor", "left": 0, "of": 1}
    calls = site.gemini.calls
    run = start(page, "Flooded hall")
    assert run["waiting"]["type"] == "plan" and run["ai"] == {"mode": "practice", "why": "visitor"}
    assert models(run) == {"practice"} and run["dollars"] == 0 and site.gemini.calls == calls
    assert ai(site.visitor("2.2.2.2"))["mode"] == "live"  # other people are not affected


def test_clearing_cookies_does_not_give_endless_runs(tmp_path):
    site = Site(tmp_path, runs_per_address=2)
    for _ in range(2):
        assert start(site.visitor(), "Vague report")["ai"]["mode"] == "live"
    assert ai(site.visitor())["why"] == "address"
    assert start(site.visitor(), "Vague report")["ai"] == {"mode": "practice", "why": "address"}


def test_daily_budget_stops_new_runs_and_the_rest_of_a_running_one(tmp_path):
    site = Site(tmp_path, dollars_per_day=0.001)
    page = site.visitor()
    run = start(page, "Flooded hall")  # the first run is let in, and spends the budget
    assert run["ai"]["mode"] == "live"
    calls = site.gemini.calls
    done = answer(page, run, {"approve": True, "option": 1})
    assert done["status"] == "applied" and done["ai"] == {"mode": "practice", "why": "budget"}
    assert models(done) == {MODELS[0], "practice"} and site.gemini.calls == calls
    other = site.visitor("2.2.2.2")
    assert ai(other)["why"] == "budget"
    assert start(other, "Flooded hall")["ai"] == {"mode": "practice", "why": "budget"}
    site.day = uuid.uuid4().hex  # the next day
    assert ai(other)["mode"] == "live"


@pytest.mark.parametrize("when", ["start", "clarify"])
def test_gemini_down_carries_on_in_practice(tmp_path, when):
    site = Site(tmp_path)
    page = site.visitor()
    if when == "start":
        site.gemini.down = True
        run = start(page, "Flooded hall")
    else:
        run = start(page, "Vague report")
        site.gemini.down = True
        run = answer(page, run, "The Great Hall, all day Wednesday")
    assert run["waiting"]["type"] == "plan" and run["error"] is None
    assert run["ai"] == {"mode": "practice", "why": "outage"}
    assert [e for e in run["events"] if e["event"] == "model_failed"]  # the real failures stay visible
    assert ai(page)["left"] == 15  # not the visitor's fault, so not counted


def test_limits_and_mode_survive_a_restart(tmp_path):
    site = Site(tmp_path, runs_per_visitor=1)
    page = site.visitor()
    run = start(page, "Flooded hall")
    site.boot()
    again = site.visitor(cookies=dict(page.cookies))
    assert ai(again)["why"] == "visitor"
    assert again.get(f"/api/runs/{run['id']}").json()["ai"] == {"mode": "live", "why": None}
    assert answer(again, run, {"approve": True, "option": 1})["ai"]["mode"] == "live"


def test_crash_and_resume_stay_live(tmp_path):
    page = Site(tmp_path).visitor()
    run = start(page, "Flooded hall", ["crash"])
    assert run["interrupted"] and run["ai"]["mode"] == "live"
    page.post(f"/api/runs/{run['id']}/resume", json={})
    run = wait(page, run["id"])
    assert run["waiting"]["type"] == "plan" and run["ai"]["mode"] == "live"


def test_timed_out_calls_count_towards_the_budget(tmp_path):
    site = Site(tmp_path)
    page = site.visitor()

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    llm = Gemini(genai.Client(api_key="x", http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(slow)), retry_options=types.HttpRetryOptions(attempts=1))))
    db, saver = open_storage(tmp_path, os.environ.get("TEST_DATABASE_URL"))
    page = TestClient(create_app(db, saver, llm, "live", practice_llm(delay=0), site.meter))
    page.get("/api/state")
    run = start(page, "Vague report")
    assert run["ai"]["why"] == "outage" and run["dollars"] == 0  # shown costs are only real ones
    with db.transaction("x") as sql:
        assert sql("SELECT dollars FROM ai_spend WHERE day = ?", (site.day,)).fetchone()[0] == pytest.approx(0.18)  # three models, each asked three times


class TwoProviders(Site):
    """A live server with a second AI provider standing by."""

    def boot(self):
        self.backup = getattr(self, "backup", None) or FakeGemini()
        db, saver = open_storage(self.folder, os.environ.get("TEST_DATABASE_URL"))
        self.meter = Meter(db, self.limits, today=lambda: self.day)
        second = self.backup.llm()
        second.NAME = "Second AI"
        self.app = create_app(db, saver, self.gemini.llm(), "live", practice_llm(delay=0), self.meter, backups=[second])


def down(page):
    return page.get("/api/state").json()["ai_down"]


def test_a_second_provider_takes_over_before_practice_mode(tmp_path):
    site = TwoProviders(tmp_path)
    page = site.visitor()
    site.gemini.down = True
    run = start(page, "Flooded hall")
    assert run["waiting"]["type"] == "plan" and run["ai"]["mode"] == "live"
    switched = [e for e in run["events"] if e["event"] == "switched"]
    assert [e["to"] for e in switched] == ["Second AI"] and site.backup.calls
    assert not down(page)


def test_the_page_says_when_no_provider_answers_until_one_does(tmp_path):
    site = TwoProviders(tmp_path)
    page = site.visitor()
    assert not down(page)
    site.gemini.down = site.backup.down = True
    run = start(page, "Flooded hall")
    assert run["waiting"]["type"] == "plan" and run["ai"] == {"mode": "practice", "why": "outage"}
    assert [e["to"] for e in run["events"] if e["event"] == "switched"] == ["Second AI", None]
    # A new run still tries live AI, so the page must not promise that it works.
    assert ai(page)["mode"] == "live" and down(page)
    site.gemini.down = site.backup.down = False
    other = site.visitor("2.2.2.2")
    assert start(other, "Flooded hall")["ai"]["mode"] == "live"
    assert not down(page)
