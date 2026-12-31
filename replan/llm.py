"""The only place that talks to an AI model: Gemini by default, or OpenAI (REPLAN_PROVIDER=openai).

ask() returns an answer that matches a schema and passes the caller's own checks,
or raises AgentUnavailable. It never returns something half-right.
"""

from __future__ import annotations

import copy
import json
import os
import re
import ssl
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Sequence, TypeVar

import certifi
import httpx
from google import genai
from google.genai import types

# The SDK has no public path for these yet, so its version is pinned in requirements.txt.
from google.genai._interactions_errors import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import BaseModel

# When one is over its quota or overloaded, the next takes over. The two fast ones come
# first: they answer in seconds, and they are separate models, so one can cover for the other.
MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium")

# US dollars per million tokens on the paid tier: input, cached input, output with thinking.
# From https://aistudio.google.com/docs/pricing on 30 December 2026.
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
    "gemini-3.1-flash-lite": (0.25, 0.025, 1.50),
    "gemini-helium": (1.50, 0.075, 7.50),
}
# A call that times out may still be billed, and nobody tells us how much. Count this
# towards the daily limit, so that the limit errs on the safe side.
TIMED_OUT_DOLLARS = 0.02

MAX_TOKENS = 16_000
MAX_REPAIRS = 1  # second chances after an unusable answer
MISREADINGS = {"wrong_day", "wrong_hall", "left_out", "one_too_many"}  # mistakes a failure test can plant in a reading
MAX_TOOL_CALLS = 6
SHOWN = 1500  # characters of a rejected answer kept for the trace
TIMEOUT_MS = 20_000
# Gemini usually answers in 1 to 9 seconds. Past this, the next model is the better bet, if
# there is one.
MOVE_ON_SECONDS = 12
# Google's "high demand" errors and its limits per minute often clear in seconds. If every model fails, wait
# this long and ask again, twice, rather than finish the run without AI.
PAUSES = (3, 10)
PATIENCE_SECONDS = 60  # no call starts later than this after the first one
SHORT_LIMIT_SECONDS = 20  # a limit that lifts within this time is worth waiting for
REST_SECONDS = 60  # how long a model that just failed goes to the back of the queue

T = TypeVar("T", bound=BaseModel)


def _trusted() -> ssl.SSLContext:
    """Trust the computer's own certificate list as well as Python's.

    Antivirus programs that scan secure connections add their certificate only to the
    computer's list, so without this every call to Gemini fails on such a computer.
    """
    context = ssl.create_default_context(cafile=certifi.where())
    context.load_default_certs()
    return context


class AgentUnavailable(RuntimeError):
    """The AI model gave no usable answer. Callers fall back or stop cleanly."""

    trace: Sequence[dict] = ()  # what was tried, so the failures stay on record


class NoModel(AgentUnavailable):
    """No model could be reached at all, as opposed to one that answered badly."""


class _Unusable(AgentUnavailable):
    """This model answered, but never with anything that passed the checks. Another one might."""


def _limit_lifts(why: str) -> float | None:
    """How long until this limit lifts, if the provider says it is soon: "Please retry in 14.2s"."""
    said = re.search(r"(?:retry|try again) in ((?:\d+h)?(?:\d+m)?)(\d+(?:\.\d+)?)s\b", why)
    return float(said[2]) if said and not said[1] and float(said[2]) <= SHORT_LIMIT_SECONDS else None


class _ModelFailed(Exception):
    """This model can't answer right now. Another one might."""

    def __init__(self, why: str, simulated: bool = False, maybe_billed: bool = False) -> None:
        super().__init__(why)
        self.simulated = simulated
        self.wait = _limit_lifts(why) if why.startswith("error 429") else 0  # None: asking again soon won't help
        self.maybe_billed = maybe_billed


class SimulatedCrash(RuntimeError):
    """Raised by the 'crash' break-it switch. Nothing catches it, just like a real crash."""


# Break-it switches. Each one fires once, on the next model call it applies to.
FAULTS = ("timeout", "bad_answer", "crash")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    inputs: type[BaseModel]
    run: Callable[[Any], Any]  # raise ValueError to tell the model what was wrong

    def definition(self) -> dict:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.inputs.model_json_schema(),
        }


def _count(model: str, usage) -> dict:
    """Every token Google bills for. Thinking is billed as output but reported separately."""
    if not usage:
        return {}
    cached = usage.total_cached_tokens or 0
    sent = (usage.total_input_tokens or 0) + (usage.total_tool_use_tokens or 0)
    written, thought = usage.total_output_tokens or 0, usage.total_thought_tokens or 0
    count = {"input_tokens": sent, "output_tokens": written, "thinking_tokens": thought}
    if model in PRICES:
        new, again, out = PRICES[model]
        count["dollars"] = round(((sent - cached) * new + cached * again + (written + thought) * out) / 1e6, 6)
    return count


def _user(text: str) -> dict:
    return {"type": "user_input", "content": [{"type": "text", "text": text}]}


class Gemini:
    NAME = "Gemini"

    def __init__(
        self,
        client: genai.Client | None = None,
        models: Sequence[str] = MODELS,
        on_event: Callable[[dict], None] | None = None,
    ) -> None:
        self._client = client
        self._models = tuple(models)
        self._failed_at: dict[str, float] = {}
        self.pauses: Sequence[float] = PAUSES  # empty: when every model fails, don't ask again
        self._on_event = on_event
        self._faults: set[str] = set()
        self._carried: list[dict] = []

    def for_run(
        self, on_event: Callable[[dict], None], faults: Iterable[str] = (), carried: Iterable[dict] = (),
    ) -> Gemini:
        """A copy for one run. It shares the connection and what is known about busy models.

        `carried` holds trace entries that were never saved. The next answer's trace takes them along.
        """
        try:
            self._connect()
        except AgentUnavailable:
            pass  # reported when a call is actually made
        run = copy.copy(self)
        run._on_event, run._faults, run._carried = on_event, set(faults), list(carried)
        return run

    def resting(self) -> bool:
        """Whether every model failed within the last minute."""
        now = time.monotonic()
        return all(m in self._failed_at and now - self._failed_at[m] < REST_SECONDS for m in self._models)

    def event(self, agent: str, event: str, **detail) -> dict:
        """Make a trace entry and show it live."""
        entry = {"id": uuid.uuid4().hex[:12], "at": time.time(), "agent": agent, "event": event, **detail}
        if self._on_event:
            self._on_event(entry)
        return entry

    def _fault(self, name: str) -> bool:
        if name in self._faults:
            self._faults.discard(name)
            return True
        return False

    def _connect(self) -> genai.Client:
        if self._client is None:
            try:
                # Finds GEMINI_API_KEY itself. No SDK retries: the next model is a better
                # bet than asking a busy one again.
                self._client = genai.Client(http_options=types.HttpOptions(
                    httpx_client=httpx.Client(verify=_trusted(), timeout=TIMEOUT_MS / 1000),
                    timeout=TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)))
            except ValueError as error:
                raise NoModel("No Gemini key found. Set GEMINI_API_KEY and try again.") from error
        return self._client

    def ask(
        self,
        agent: str,
        system: str,
        data: dict,
        schema: type[T],
        *,
        thinking: str = "medium",
        tools: Sequence[Tool] = (),
        validate: Callable[[T], None] | None = None,
        spoil: Callable[[T, str], T | None] | None = None,
    ) -> tuple[T, list[dict]]:
        """Return (answer, trace). `validate` raises ValueError to reject an answer.

        `spoil` plants the misreading a failure test asks for, or returns None if this answer can't take it.
        """
        trace: list[dict] = []
        carried, self._carried = self._carried, []
        try:
            answer = self._try_models(agent, system, data, schema, thinking, tools, validate, trace)
        except AgentUnavailable as error:
            error.trace = [*carried, *trace]
            raise
        for kind in sorted(self._faults & MISREADINGS) if spoil else ():
            if (wrong := spoil(answer, kind)) is not None and self._fault(kind):
                answer = wrong
                trace.append(self.event(agent, "misread", kind=kind, simulated=True))
        # Exactly what the agent concluded, after every check. Nothing here is reworded, unless a test planted a mistake.
        trace.append(self.event(
            agent, "answer", answer=answer.model_dump(),
            recovered_from=sorted({e["event"] for e in trace} & {"rejected", "model_failed"})))
        return answer, [*carried, *trace]

    def _try_models(self, agent, system, data, schema, thinking, tools, validate, trace):
        why = ""
        started = time.monotonic()
        resting = {m for m, at in self._failed_at.items() if started - at < REST_SECONDS}
        models = sorted(self._models, key=lambda m: m in resting)  # keeps the order otherwise
        # If they were all failing a moment ago, they have been waited for already.
        for pause in (*(() if self.resting() else self.pauses), None):
            again: dict[str, float] = {}
            unusable = None
            for model in models:
                if why and time.monotonic() - started > PATIENCE_SECONDS:
                    break
                # Each model starts the conversation afresh: a model's saved reasoning is
                # signed, and another model may not accept it.
                try:
                    answer = self._converse(model, agent, system, data, schema, thinking, tools, validate, trace)
                    self._failed_at.pop(model, None)
                    return answer
                except _Unusable as error:
                    if agent != "intake":  # plain code can do the others' work, but nothing else can read a report
                        raise
                    unusable, why = error, str(error)
                except _ModelFailed as error:
                    why = str(error)
                    if not error.simulated:
                        self._failed_at[model] = time.monotonic()
                        if error.wait is not None:
                            again[model] = error.wait
                    trace.append(self.event(
                        agent, "model_failed", model=model, why=why, simulated=error.simulated,
                        **({"maybe_dollars": TIMED_OUT_DOLLARS} if error.maybe_billed else {})))
            if unusable:  # waiting is for busy models
                raise unusable
            if pause is None or not again:
                break
            pause = max(pause, min(again.values()))
            if time.monotonic() - started + pause > PATIENCE_SECONDS:
                break
            trace.append(self.event(agent, "waited", seconds=round(pause)))
            time.sleep(pause)
            models = [m for m in models if again.get(m, pause + 1) <= pause]
        raise NoModel(f"No {self.NAME} model is available right now. Last error: {why}")

    def _converse(self, model, agent, system, data, schema, thinking, tools, validate, trace):
        history: list[dict] = [_user(json.dumps(data, ensure_ascii=False))]
        by_name = {t.name: t for t in tools}
        repairs = tool_calls = 0
        asked: set[str] = set()

        # Each turn is either a tool round, a repair, or the final answer.
        for _ in range(MAX_TOOL_CALLS + MAX_REPAIRS + 2):
            # Not during intake, so that there is saved progress to come back to.
            if agent not in ("intake", "reviewer") and self._fault("crash"):
                raise SimulatedCrash
            if self._fault("timeout"):
                raise _ModelFailed("timed out", simulated=True)
            if repairs < MAX_REPAIRS and self._fault("bad_answer"):
                repairs += 1
                trace.append(self.event(agent, "rejected", why="the answer was broken JSON", simulated=True))
                continue
            reply = self._send(model, agent, system, history, schema, thinking, tools, trace)
            history_after = history + [s.model_dump(exclude_none=True) for s in reply.steps or []]

            if reply.status == "requires_action":
                history = history_after
                for step in reply.steps:
                    if step.type == "function_call":
                        tool_calls += 1
                        history.append(self._run_tool(agent, step, by_name, tool_calls, trace))
                        # A model that repeats itself or runs out of calls can go round in
                        # circles. Without its tools, all it can do is answer.
                        question = json.dumps([step.name, step.arguments], sort_keys=True)
                        if question in asked or tool_calls >= MAX_TOOL_CALLS:
                            tools = ()
                        asked.add(question)
                continue

            if reply.status not in ("completed", "incomplete"):
                raise _ModelFailed(f"the request ended as {reply.status}")

            problem = None
            if reply.status == "completed" and reply.output_text:
                try:
                    answer = schema.model_validate_json(reply.output_text)
                    if validate:
                        validate(answer)
                    return answer
                except ValueError as error:  # includes pydantic's ValidationError
                    problem = str(error)

            why = problem or f"the answer was {'cut off' if reply.status == 'incomplete' else 'empty'}"
            trace.append(self.event(agent, "rejected", why=why, said=(reply.output_text or "")[:SHOWN]))
            if repairs == MAX_REPAIRS:
                raise _Unusable(f"No usable answer from the {agent} agent: {why}")
            repairs += 1
            if problem:  # otherwise there is nothing to correct, so simply ask again
                history = history_after + [_user(f"That answer was rejected: {problem}\nPlease correct it.")]
        raise _Unusable(f"The {agent} agent did not finish within its limits")

    def _run_tool(self, agent: str, call, by_name: dict[str, Tool], count: int, trace: list[dict]) -> dict:
        error = False
        try:
            if count > MAX_TOOL_CALLS:
                raise ValueError("Tool limit reached. Give your final answer now.")
            if call.name not in by_name:
                raise ValueError(f"You do not have a tool called {call.name}")
            tool = by_name[call.name]
            output = tool.run(tool.inputs.model_validate(call.arguments))
        except ValueError as problem:
            error, output = True, str(problem)
        trace.append(self.event(agent, "tool", tool=call.name, input=call.arguments, output=output))
        return {
            "type": "function_result",
            "name": call.name,
            "call_id": call.id,
            "is_error": error,
            "result": [{"type": "text", "text": json.dumps(output)}],
        }

    def _send(self, model, agent, system, history, schema, thinking, tools, trace):
        client = self._connect()
        started = time.monotonic()
        try:
            reply = client.interactions.create(
                model=model,
                store=False,  # don't keep the conversation on Google's servers for later use
                timeout=TIMEOUT_MS / 1000 if model == self._models[-1] else MOVE_ON_SECONDS,
                system_instruction=system,
                input=history,
                generation_config={"thinking_level": thinking, "max_output_tokens": MAX_TOKENS},
                response_format={
                    "type": "text", "mime_type": "application/json", "schema": schema.model_json_schema()},
                **({"tools": [t.definition() for t in tools]} if tools else {}),
            )
        except APIConnectionError as error:  # includes timeouts
            raise _ModelFailed(type(error).__name__, maybe_billed=isinstance(error, APITimeoutError)) from error
        except APIStatusError as error:
            # 404: a model that this project can't use. The others may still work.
            if error.status_code in (404, 408, 409, 429) or error.status_code >= 500:
                raise _ModelFailed(f"error {error.status_code}: {str(error)[:300]}") from error
            raise NoModel(f"Gemini rejected the request ({error.status_code}): {error}") from error
        trace.append(self.event(
            agent, "call", model=model, status=reply.status,
            seconds=round(time.monotonic() - started, 1), **_count(model, reply.usage),
        ))
        return reply


# --- OpenAI ---------------------------------------------------------------------------------

# Chosen with REPLAN_PROVIDER=openai, or when OPENAI_API_KEY is the only key set. OPENAI_MODELS
# overrides the list, comma-separated. As with Gemini, the next model covers for a busy one.
OPENAI_MODELS = ("gpt-5-mini", "gpt-4.1-mini")
OPENAI_URL = "https://api.openai.com/v1/chat/completions"

# US dollars per million tokens: input, cached input, output with reasoning.
# From https://openai.com/api/pricing on 30 December 2026.
OPENAI_PRICES = {
    "gpt-5-mini": (0.25, 0.025, 2.00),
    "gpt-5-nano": (0.05, 0.005, 0.40),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
}
# A model missing from the list above is charged at this rate towards the daily limit, so
# that the limit can only err on the safe side.
UNKNOWN_PRICE = (5.00, 5.00, 20.00)


@dataclass
class _Step:
    """One step of an OpenAI reply, in the shape the shared conversation loop reads."""

    type: str
    id: str = ""
    name: str = ""
    arguments: dict | None = None
    text: str = ""

    def model_dump(self, exclude_none: bool = False) -> dict:
        return {"type": self.type, "id": self.id, "name": self.name, "arguments": self.arguments, "text": self.text}


@dataclass
class _Reply:
    status: str  # "completed", "incomplete", "requires_action" or "failed"
    steps: list[_Step]
    output_text: str


def _openai_count(model: str, usage: dict | None) -> dict:
    """Every token OpenAI bills for. Reasoning is billed as output and counted inside it."""
    if not usage:
        return {}
    sent, written = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    thought = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
    new, again, out = OPENAI_PRICES.get(model, UNKNOWN_PRICE)
    return {"input_tokens": sent, "output_tokens": written - thought, "thinking_tokens": thought,
            "dollars": round(((sent - cached) * new + cached * again + written * out) / 1e6, 6)}


def _messages(system: str, schema: type[BaseModel], history: list[dict]) -> list[dict]:
    """The shared history, as OpenAI chat messages. Consecutive tool calls become one assistant turn."""
    rules = (f"{system}\n\nReply with one JSON object only, matching this JSON schema exactly:\n"
             f"{json.dumps(schema.model_json_schema(), ensure_ascii=False)}")
    out: list[dict] = [{"role": "system", "content": rules}]
    for item in history:
        kind = item.get("type")
        if kind == "user_input":
            out.append({"role": "user", "content": "".join(c.get("text", "") for c in item["content"])})
        elif kind == "function_call":
            call = {"id": item["id"], "type": "function",
                    "function": {"name": item["name"], "arguments": json.dumps(item.get("arguments") or {})}}
            if out[-1]["role"] == "assistant" and "tool_calls" in out[-1]:
                out[-1]["tool_calls"].append(call)
            else:
                out.append({"role": "assistant", "content": None, "tool_calls": [call]})
        elif kind == "function_result":
            out.append({"role": "tool", "tool_call_id": item["call_id"], "content": "".join(r.get("text", "") for r in item["result"])})
        elif kind == "model_output":
            out.append({"role": "assistant", "content": item.get("text", "")})
    return out


class OpenAIChat(Gemini):
    """The same agents on OpenAI's chat completions API. Everything above the wire is shared."""

    NAME = "OpenAI"

    def __init__(self, client: httpx.Client | None = None, models: Sequence[str] | None = None,
                 on_event: Callable[[dict], None] | None = None, key: str | None = None) -> None:
        listed = [m.strip() for m in os.environ.get("OPENAI_MODELS", "").split(",") if m.strip()]
        super().__init__(client=client, models=models or listed or OPENAI_MODELS, on_event=on_event)
        self._key = key if key is not None else os.environ.get("OPENAI_API_KEY", "")

    def _connect(self) -> httpx.Client:
        if not self._key:
            raise NoModel("No OpenAI key found. Set OPENAI_API_KEY and try again.")
        if self._client is None:
            self._client = httpx.Client(verify=_trusted(), timeout=TIMEOUT_MS / 1000)
        return self._client

    def _send(self, model, agent, system, history, schema, thinking, tools, trace):
        client = self._connect()
        body: dict = {"model": model, "messages": _messages(system, schema, history),
                      "response_format": {"type": "json_object"}, "max_completion_tokens": MAX_TOKENS, "store": False}
        if model.startswith(("gpt-5", "o")):  # reasoning models; the others reject this setting
            body["reasoning_effort"] = thinking
        if tools:
            body["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.inputs.model_json_schema()}} for t in tools]
        started = time.monotonic()
        try:
            response = client.post(OPENAI_URL, json=body, headers={"Authorization": f"Bearer {self._key}"})
        except httpx.TimeoutException as error:
            raise _ModelFailed(type(error).__name__, maybe_billed=True) from error
        except httpx.TransportError as error:
            raise _ModelFailed(type(error).__name__) from error
        if response.status_code != 200:
            detail = response.text[:300]
            try:  # OpenAI says why in error.message, and what kind in error.code, e.g. insufficient_quota
                problem = response.json()["error"]
                detail = f"{problem.get('code') or problem.get('type') or ''}: {problem.get('message', '')}"[:300]
            except (ValueError, KeyError, TypeError):
                pass
            if response.status_code in (404, 408, 409, 429) or response.status_code >= 500:
                raise _ModelFailed(f"error {response.status_code}: {detail}")
            raise NoModel(f"OpenAI rejected the request ({response.status_code}): {detail}")
        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        message, finish = choice.get("message") or {}, choice.get("finish_reason")
        calls = message.get("tool_calls") or []
        if calls:
            status = "requires_action"
            steps = []
            for c in calls:
                try:
                    arguments = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    arguments = {}  # the tool's own checks then tell the model what was wrong
                steps.append(_Step("function_call", id=c["id"], name=c["function"]["name"], arguments=arguments))
        else:
            status = {"stop": "completed", "length": "incomplete"}.get(finish, "failed")
            steps = [_Step("model_output", text=message.get("content") or "")]
        trace.append(self.event(
            agent, "call", model=data.get("model", model), status=status,
            seconds=round(time.monotonic() - started, 1), **_openai_count(model, data.get("usage"))))
        if status == "failed":
            raise _ModelFailed(f"the request ended as {finish}")
        return _Reply(status, steps, message.get("content") or "")


def provider() -> str:
    """Which provider a live server uses: REPLAN_PROVIDER, else OpenAI only when its key is the only one."""
    chosen = os.environ.get("REPLAN_PROVIDER", "").strip().lower()
    if chosen in ("gemini", "openai"):
        return chosen
    return "openai" if os.environ.get("OPENAI_API_KEY") and not os.environ.get("GEMINI_API_KEY") else "gemini"


def live_llms() -> list[Gemini]:
    """The provider a live server uses, then the other one if it has a key too."""
    both = [OpenAIChat, Gemini] if provider() == "openai" else [Gemini, OpenAIChat]
    has_key = {OpenAIChat: "OPENAI_API_KEY", Gemini: "GEMINI_API_KEY"}
    llms = [both[0](), *([both[1]()] if os.environ.get(has_key[both[1]]) else [])]
    for llm in llms[:-1]:
        llm.pauses = ()  # another provider is a better bet than waiting for this one
    return llms


def live_llm() -> Gemini:
    return live_llms()[0]
