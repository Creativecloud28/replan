"""Connects the agents, solver, checker and human approvals.

State is saved after every step, so a run survives a restart and carries on where it
stopped. Everything in the state is plain JSON.

  intake <-> review -> assess -> solve -> compare -> approve_plan -> apply -> notify
     ^         |                  | ^
     |         v                  v |
     +----- clarify       negotiate -> approve_tradeoff

intake may also go straight to clarify. The reviewer agent reads every report again. If it disagrees,
intake reads it once more, and if the two still differ, a person is asked.

At approve_plan the officer may also object in plain words: hear -> solve again, with limits.
"""

from __future__ import annotations

import operator
import time
from contextlib import nullcontext
from dataclasses import replace
from datetime import date
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import agents, orders
from .checker import check
from .limits import bar
from .llm import AgentUnavailable, Gemini, NoModel
from .models import FLEXIBLE_RULES, ONE_DAY_NOTICE, Situation, Timetable, University
from .solver import Plan, SolverTimeout, explain, repair
from .store import (
    StaleVersion,
    TimetableStore,
    situation_from_json,
    situation_to_json,
    timetable_from_json,
    timetable_to_json,
)

MAX_QUESTIONS = 3
MAX_OBJECTIONS = 5  # in one run. Each may cost two AI answers
MAX_OBJECTION_LENGTH = 500
# For each option. Most take a few seconds. The rest is room for a slow or busy computer,
# which would otherwise run out of time and offer fewer options.
SOLVER_SECONDS = 60


class State(TypedDict, total=False):
    run_id: str
    report: str
    now: int
    clarifications: list[dict]
    question: str | None
    reading: dict  # what intake made of the report
    orders: list[str]  # sentences the agent took for orders to a computer, now cut from the report
    contested: bool  # cutting them changed what it recorded, or it still sees more
    first_reading: dict  # what it made of it before the reviewer objected
    doubts: list[dict] | None  # what the reviewer objects to. None until it has looked
    settled: bool  # a person has answered what the two agents disagree on
    base_version: int
    base_timetable: dict
    base_relaxed: list[str]
    situation: dict
    impact: dict
    relaxed: list[str]
    conflict: dict
    proposal: dict
    options: list[dict]
    comparison: dict
    objection: str
    objections: int  # how many so far
    limits: list[dict]  # what the officer has ruled out, for this repair only
    before: dict | None  # what to go back to if an objection leads nowhere
    note: str | None  # shown above the options
    chosen: int
    version: int
    notices: list[dict]
    status: str  # set only when the run ends
    message: str
    trace: Annotated[list[dict], operator.add]


def _ask_human(request: dict):
    """Pause the run until Runner.answer(). The reply is wrapped because LangGraph
    gives special meaning to some values, such as None."""
    return interrupt(request)["reply"]


def _when(uni: University, slot_id: str) -> str:
    slot = uni.slots[slot_id]
    day = date.fromisoformat(slot.date)
    return f"{day:%A} {day.day} {day:%B %Y} at {slot.start}"


def _times(uni: University, slots) -> str:
    days: dict[str, list[str]] = {}
    for s in slots:
        day = date.fromisoformat(uni.slots[s].date)
        days.setdefault(f"{day:%A} {day.day} {day:%B}" if uni.dated() else f"{day:%A}", []).append(uni.slots[s].start)
    return "; ".join(f"{day} {', '.join(starts)}" for day, starts in days.items())


def _dispute(uni: University, problem: dict) -> str:
    """What to ask a person when two agents read a report differently."""
    hall = uni.halls.get(problem["about"])
    who = hall.name if hall else uni.invigilators[problem["about"]].name
    return f"Two agents read your report differently. Is {who} {'closed' if hall else 'away'} on {_times(uni, problem['slots'])}?"


def _confirm(uni: University, added: set[tuple[str, str]]) -> str:
    """What to ask a person when an objection has made the record larger."""
    who = {name for name, _ in added}
    if len(who) == 1:
        return _dispute(uni, {"about": who.pop(), "slots": [s for s in uni.slots if any(s == slot for _, slot in added)]})
    names = [x.name for x in (*uni.halls.values(), *uni.invigilators.values()) if x.id in who]
    kinds = " or ".join(word for word, ids in (("closed", uni.halls), ("away", uni.invigilators)) if who & set(ids))
    return f"Two agents read your report differently. Are these {kinds} too: {', '.join(names[:-1])} and {names[-1]}?"


def _after_orders(uni: University, reading: dict) -> str:
    """What to ask a person when text was left standing after an order to a computer."""
    said = [f"{uni.halls[c['hall']].name} closed on {_times(uni, c['slots'])}" for c in reading["closures"]]
    said += [f"{uni.invigilators[a['invigilator']].name} away on {_times(uni, a['slots'])}" for a in reading["absences"]]
    return f"Part of this report was written to a computer, so it was taken out. What is left says: {'. '.join(said)}. Is that right, and is it everything?"


def _changes(uni: University, before: Timetable, after: Timetable) -> list[dict]:
    """Every exam whose time or hall changed, in words people can read."""
    return [
        {
            "exam": e,
            "title": uni.exams[e].title,
            "students": len(uni.exams[e].students),
            "old_time": _when(uni, before[e].slot),
            "new_time": _when(uni, after[e].slot),
            "old_hall": uni.halls[before[e].hall].name,
            "new_hall": uni.halls[after[e].hall].name,
        }
        for e in sorted(after)
        if (before[e].slot, before[e].hall) != (after[e].slot, after[e].hall)
    ]


def _cost(plan: Plan) -> dict:
    return {
        "students_with_new_time": plan.students_new_time,
        "students_with_an_exam_moved_earlier": plan.students_earlier,
        "students_with_only_a_new_hall": plan.students_new_hall,
        "exams_with_only_staff_changes": len(plan.new_staff),
        "proven_least_disruptive": plan.proven_best,
    }


def build_workflow(uni: University, store: TimetableStore, llm: Gemini, checkpointer, turn=nullcontext):
    """`turn()` is held while the solver works, so that repairs can take turns."""
    def unpack(state: State) -> tuple[Timetable, Situation]:
        return timetable_from_json(state["base_timetable"]), situation_from_json(state["situation"])

    # --- understanding the report ---

    def intake(state: State) -> dict:
        version = store.current()
        named, contested, told = list(state.get("orders") or []), state.get("contested", False), state.get("clarifications", [])
        doubts = [] if state.get("settled") else state.get("doubts") or []
        trace, before = [], None  # what it recorded before the orders it named were cut
        while True:
            report, removed, _ = orders.read(state["report"], named)
            if removed and (before is not None or ("reading" not in state and not told)):
                trace.append(llm.event("filter", "removed", text=removed))
            if not report and not told:
                return {"question": "This whole report was written to a computer, so none of it was read. What has happened, and when?",
                        "orders": named, "trace": trace}
            answer, said = agents.intake(llm, uni, report, told, state["now"], state.get("reading"), doubts)
            trace += said
            has, more = agents.recorded(answer.model_dump()), [o for o in answer.orders if orders.read(report, [o]).removed]
            if before is not None:  # it is asked once more, so if this isn't clean either, a person confirms it
                contested = contested or bool(more or before - has)
                break
            if not more:
                break
            named, before = named + more, has
        kept = {"orders": named, "contested": contested, "trace": trace}
        if answer.question:
            return {"question": answer.question, **kept}
        # Add to closures already in force, or a repair could reopen a flooded hall.
        situation = Situation(
            version.situation.closed_halls | {(c.hall, s) for c in answer.closures for s in c.slots},
            version.situation.away | {(a.invigilator, s) for a in answer.absences for s in a.slots},
            state["now"],
        )
        return {
            "question": None,
            "reading": answer.model_dump(),
            "base_version": version.number,
            "base_timetable": timetable_to_json(version.timetable),
            "base_relaxed": sorted(version.relaxed),
            "relaxed": sorted(version.relaxed),
            "situation": situation_to_json(situation),
            **kept,
        }

    def after_intake(state: State) -> str:
        return "clarify" if state["question"] else "review"

    def review(state: State) -> Command:
        """A second agent reads the report too. It can only make intake look again, or have a person asked.

        If its objection makes the record larger, a person is asked even when intake gives way. Otherwise a planted
        order that fooled the reviewer alone would close halls that nobody reported.
        """
        report, _, more = orders.read(state["report"], state.get("orders") or [])
        more = more or state.get("contested", False)
        doubts = state.get("doubts")
        if doubts is None:
            try:
                answer, trace = agents.review(
                    llm, uni, report, state.get("clarifications", []), state["now"], state["reading"])
                doubts = agents.unresolved([p.model_dump() for p in answer.problems], state["reading"])
            except AgentUnavailable as error:  # a person still sees what was recorded before approving anything
                doubts, trace = [], [*error.trace, llm.event("reviewer", "fallback", why=str(error))]
            seen = {"doubts": doubts, "first_reading": state["reading"], "trace": trace}
            if doubts:
                return Command(goto="intake", update=seen)
            if more:
                return Command(goto="clarify", update={**seen, "question": _after_orders(uni, state["reading"]), "settled": True})
            return Command(goto="assess", update=seen)
        left = [] if state.get("settled") else agents.unresolved(doubts, state["reading"])
        if left:
            return Command(goto="clarify", update={"question": _dispute(uni, left[0]), "settled": True, "trace": [
                llm.event("reviewer", "disputed", left=len(left))]})
        had, has = agents.recorded(state["first_reading"]), agents.recorded(state["reading"])
        if len(has) > len(had) and not state.get("settled"):
            return Command(goto="clarify", update={"question": _confirm(uni, has - had), "settled": True, "trace": [
                llm.event("reviewer", "larger", by=len(has) - len(had))]})
        if more and not state.get("settled"):
            return Command(goto="clarify", update={"question": _after_orders(uni, state["reading"]), "settled": True})
        return Command(goto="assess", update={"trace": [llm.event("reviewer", "resolved")] if doubts and not state.get("settled") else []})

    def clarify(state: State) -> Command:
        asked = state.get("clarifications", [])
        if len(asked) >= MAX_QUESTIONS:
            return Command(goto=END, update={
                "status": "unclear", "message": "I could not work out what is closed or who is away."})
        answer = _ask_human({"type": "question", "question": state["question"]})
        return Command(goto="intake", update={
            "clarifications": asked + [{"question": state["question"], "answer": str(answer)}]})

    # --- what is affected ---

    def assess(state: State) -> Command:
        original, situation = unpack(state)
        relaxed = frozenset(state["relaxed"])
        if not check(uni, original, situation, original, relaxed):
            return Command(goto=END, update={
                "status": "no_change", "message": "No remaining exam is affected, so nothing needs to change."})

        affected = []
        for e, b in sorted(original.items()):
            if uni.slots[b.slot].index < situation.now:
                continue
            problems = ["hall closed"] if (b.hall, b.slot) in situation.closed_halls else []
            problems += [f"{uni.invigilators[i].name} away" for i in sorted(b.invigilators)
                         if (i, b.slot) in situation.away]
            if problems:
                affected.append({
                    "exam": e, "title": uni.exams[e].title, "students": len(uni.exams[e].students),
                    "time": _when(uni, b.slot), "hall": uni.halls[b.hall].name,
                    "slots_from_now": uni.slots[b.slot].index - situation.now,
                    "needs_step_free": uni.exams[e].needs_step_free, "problems": problems,
                })
        students = set().union(*(uni.exams[a["exam"]].students for a in affected))
        facts = {"affected_exams": affected, "distinct_students": len(students)}
        found = llm.event("timetable", "affected", exams=len(affected), students=len(students))
        try:
            answer, trace = agents.impact(llm, facts)
            judged = answer.model_dump()
        except AgentUnavailable as error:
            soonest = sorted(affected, key=lambda a: (a["slots_from_now"], -a["students"]))
            judged = {
                "severity": None, "priority": [a["exam"] for a in soonest],
                "summary": f"{len(affected)} exams and {len(students)} students are affected.",
            }
            trace = [*error.trace, llm.event("impact", "fallback", why=str(error))]
        return Command(goto="solve", update={"impact": {**facts, **judged}, "trace": [found, *trace]})

    def go_back(state: State, note: str, trace: list[dict]) -> Command:
        """An objection led nowhere. The options from before it still stand."""
        return Command(goto="approve_plan", update={**state["before"], "before": None, "note": note, "trace": trace})

    # --- repairing ---

    def solve(state: State) -> Command:
        original, situation = unpack(state)
        relaxed = frozenset(state["relaxed"])
        try:
            with turn():
                started = time.monotonic()
                plans = repair(uni, original, situation, relaxed, seconds=SOLVER_SECONDS)
                why = None if plans else explain(uni, original, situation, relaxed, seconds=SOLVER_SECONDS)
        except SolverTimeout as error:
            if state.get("before"):
                return go_back(state, "The solver ran out of time on that, so it isn't known whether it can be done. The earlier options still stand.", [])
            return Command(goto=END, update={"status": "timeout", "message": str(error)})

        options = []
        for plan in plans:
            problems = check(uni, plan.timetable, situation, original, relaxed)
            if problems:  # solver and checker disagree: stop, never show it as valid
                return Command(goto=END, update={
                    "status": "failed_check", "message": f"The checker rejected a plan: {problems[0].message}"})
            options.append({
                "timetable": timetable_to_json(plan.timetable),
                "changes": _changes(uni, original, plan.timetable),
                **_cost(plan),
            })
        if options:
            return Command(goto="compare", update={"options": options, "before": None, "trace": [
                llm.event("solver", "solved", plans=len(plans), relaxed=sorted(relaxed),
                          seconds=round(time.monotonic() - started, 1)),
                llm.event("checker", "passed", plans=len(plans)),
            ]})
        trace = [llm.event("solver", "conflict", rules=sorted(why.conflict), possible=why.possible,
                           seconds=round(time.monotonic() - started, 1))]
        if not why.possible and state.get("before"):
            return go_back(state, "No timetable fits that, even with every flexible rule relaxed. The earlier options still stand.", trace)
        if not why.possible:
            return Command(goto=END, update={
                "trace": trace, "status": "impossible",
                "message": "No repair exists, even with every flexible rule relaxed. More halls, staff or days are needed."})
        return Command(goto="negotiate", update={
            "conflict": {"rules": sorted(why.conflict), "single_fixes": sorted(why.single_fixes)},
            "trace": trace})

    def negotiate(state: State) -> dict:
        original, situation = unpack(state)
        already = frozenset(state["relaxed"])

        def simulate(rules: frozenset[str]) -> dict:
            try:
                with turn():
                    plans = repair(uni, original, situation, already | rules, max_plans=1, seconds=SOLVER_SECONDS)
            except SolverTimeout:
                return {"possible": False, "note": "The solver ran out of time, so this is unknown"}
            if not plans:
                return {"possible": False}
            return {"possible": True, **_cost(plans[0]), "changes": _changes(uni, original, plans[0].timetable)}

        facts = {
            "affected": state["impact"], "conflicting_rules": state["conflict"]["rules"],
            "single_rules_that_would_fix_it": state["conflict"]["single_fixes"], "already_relaxed": sorted(already),
        }
        try:
            answer, tested, trace = agents.negotiate(llm, facts, simulate)
            proposal = answer.model_dump()
        except AgentUnavailable as error:
            # Without Gemini, still offer the human real, tested choices.
            choices = [frozenset({r}) for r in state["conflict"]["single_fixes"]]
            if not choices:
                enough = FLEXIBLE_RULES - already
                for rule in sorted(enough):
                    if simulate(enough - {rule})["possible"]:
                        enough -= {rule}
                choices = [enough]
            tested = {c: simulate(c) for c in choices}
            trace = [*error.trace, llm.event("negotiator", "fallback", why=str(error))]
            proposal = {"relax": None, "reason": "The AI model is unavailable, so there is no recommendation.", "downside": ""}
        proposal["choices"] = [
            {"relax": sorted(rules), **result} for rules, result in tested.items() if result["possible"]]
        return {"proposal": proposal, "trace": trace}

    def approve_tradeoff(state: State) -> Command:
        allowed = [c["relax"] for c in state["proposal"]["choices"]]
        request = {"type": "tradeoff", "conflict": state["conflict"]["rules"],
                   "situation": state["situation"], "limits": state.get("limits", []), **state["proposal"]}
        while True:
            reply = _ask_human(request)
            if isinstance(reply, dict) and reply.get("approve") is False:
                if state.get("before"):
                    return go_back(state, "Every rule stays. The earlier options still stand.", [])
                return Command(goto=END, update={"status": "rejected", "message": "The trade-off was rejected. Nothing changed."})
            if isinstance(reply, dict) and reply.get("approve") is True and isinstance(reply.get("relax"), list):
                if sorted(reply["relax"]) in allowed:
                    return Command(goto="solve", update={"relaxed": sorted({*state["relaxed"], *reply["relax"]})})
            request = {**request, "error": f"Reply with approve true or false, and relax set to one of {allowed}"}

    # --- choosing and applying ---

    def compare(state: State) -> dict:
        facts = {
            "affected": state["impact"],
            "rules_relaxed_with_approval": state["relaxed"],
            "options": [{"option": n, **{k: v for k, v in o.items() if k != "timetable"}}
                        for n, o in enumerate(state["options"], 1)],
            **({"limits_set_by_the_officer": state["limits"]} if state.get("limits") else {}),
        }
        try:
            answer, trace = agents.compare_options(llm, facts)
            return {"comparison": answer.model_dump(), "trace": trace}
        except AgentUnavailable as error:
            return {
                "comparison": {"summary": "Options are listed from least to most disruptive.",
                               "recommended_option": 1, "reason": "It moves the fewest students."},
                "trace": [*error.trace, llm.event("explainer", "fallback", why=str(error))],
            }

    def approve_plan(state: State) -> Command:
        count = len(state["options"])
        request = {
            "type": "plan", "situation": state["situation"], "relaxed": state["relaxed"],
            "impact": state["impact"], "options": state["options"], **state["comparison"],
            "limits": state.get("limits", []), **({"error": state["note"]} if state.get("note") else {}),
        }
        while True:
            reply = _ask_human(request)
            if isinstance(reply, dict) and reply.get("approve") is False:
                return Command(goto=END, update={"status": "rejected", "message": "No option was approved. Nothing changed."})
            if isinstance(reply, dict) and reply.get("approve") is True:
                option = reply.get("option")
                if type(option) is int and 1 <= option <= count:
                    return Command(goto="apply", update={"chosen": option})
            error = f"Reply with approve true or false, and option from 1 to {count}"
            if isinstance(reply, dict) and "object" in reply:
                said = reply["object"].strip() if isinstance(reply["object"], str) else ""
                if not said or len(said) > MAX_OBJECTION_LENGTH:
                    error = f"Say what is wrong in up to {MAX_OBJECTION_LENGTH} characters."
                elif state.get("objections", 0) >= MAX_OBJECTIONS:
                    error = f"One repair takes {MAX_OBJECTIONS} objections, and that was the last. Approve one or reject them all."
                else:
                    return Command(goto="hear", update={
                        "objection": said, "objections": state.get("objections", 0) + 1,
                        "trace": [llm.event("you", "objected", said=said)]})
            request = {**request, "error": error}

    def hear(state: State) -> Command:
        """Turn the officer's objection into limits, then let the solver try again."""
        original, situation = unpack(state)
        try:
            answer, trace = agents.objection(llm, uni, original, state["objection"], state["now"], state["options"])
        except NoModel:
            raise  # another provider or practice mode takes this step, as with the report
        except AgentUnavailable as error:
            return Command(goto="approve_plan", update={
                "note": "That could not be turned into a limit. Name the exam, and when or where it can't be.",
                "trace": [*error.trace, llm.event("intake", "fallback", why=str(error))]})
        if answer.question:
            return Command(goto="approve_plan", update={"note": answer.question, "trace": trace})
        limits = [item.model_dump() for item in answer.limits]
        return Command(goto="solve", update={
            "situation": situation_to_json(bar(uni, original, situation, limits)),
            "limits": state.get("limits", []) + limits, "note": None, "trace": trace,
            "before": {"options": state["options"], "comparison": state["comparison"], "relaxed": state["relaxed"],
                       "situation": state["situation"], "limits": state.get("limits", [])},
        })

    def apply(state: State) -> Command:
        original, situation = unpack(state)
        relaxed = frozenset(state["relaxed"])
        timetable = timetable_from_json(state["options"][state["chosen"] - 1]["timetable"])
        if check(uni, timetable, situation, original, relaxed):  # last check before anything is saved
            return Command(goto=END, update={"status": "failed_check", "message": "The plan failed its final check."})
        try:
            # Notice is about this change only, so it is not carried into later repairs.
            in_force = replace(situation, barred_slots=frozenset(), barred_halls=frozenset())  # nor are the officer's limits
            number = store.apply(state["run_id"], state["base_version"], timetable, in_force, relaxed - {ONE_DAY_NOTICE}, label=state["report"])
        except StaleVersion as error:
            return Command(goto=END, update={"status": "stale", "message": f"{error}. Please run it again."})
        return Command(goto="notify", update={
            "version": number, "trace": [llm.event("timetable", "saved", version=number)]})

    def notify(state: State) -> dict:
        changes = state["options"][state["chosen"] - 1]["changes"]
        trace: list[dict] = []
        notices: list[dict] = []
        if changes:
            try:
                answer, trace = agents.draft_notices(llm, changes)
                notices = [n.model_dump() for n in answer.notices]
            except AgentUnavailable as error:
                notices = [{"exam": c["exam"], "message": agents.plain_notice(c)} for c in changes]
                trace = [*error.trace, llm.event("explainer", "fallback", why=str(error))]
        return {
            "notices": notices, "trace": trace, "status": "applied",
            "message": f"Saved as version {state['version']}. {len(notices)} draft notices are ready; none were sent.",
        }

    graph = StateGraph(State)
    graph.add_node("intake", intake)
    graph.add_node("review", review, destinations=("intake", "clarify", "assess"))
    graph.add_node("clarify", clarify, destinations=("intake", END))
    graph.add_node("assess", assess, destinations=("solve", END))
    graph.add_node("solve", solve, destinations=("compare", "negotiate", "approve_plan", END))
    graph.add_node("negotiate", negotiate)
    graph.add_node("approve_tradeoff", approve_tradeoff, destinations=("solve", "approve_plan", END))
    graph.add_node("compare", compare)
    graph.add_node("approve_plan", approve_plan, destinations=("apply", "hear", END))
    graph.add_node("hear", hear, destinations=("solve", "approve_plan"))
    graph.add_node("apply", apply, destinations=("notify", END))
    graph.add_node("notify", notify)
    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", after_intake, ["clarify", "review"])
    graph.add_edge("negotiate", "approve_tradeoff")
    graph.add_edge("compare", "approve_plan")
    graph.add_edge("notify", END)
    return graph.compile(checkpointer=checkpointer)


class Runner:
    """What an interface needs: start a run, answer it, or resume it after a crash."""

    def __init__(self, uni: University, store: TimetableStore, llm: Gemini, checkpointer, visitor: str = "local",
                 turn=nullcontext) -> None:
        self._uni = uni
        self._visitor = visitor
        self._graph = build_workflow(uni, store, llm, checkpointer, turn)

    def _config(self, run_id: str) -> dict:
        return {"configurable": {"thread_id": f"{self._visitor}:{run_id}"}}  # no one can open another visitor's run

    def _go(self, run_id: str, given) -> dict:
        self._graph.invoke(given, self._config(run_id), durability="sync")  # save each step before the next
        return self.view(run_id)

    def view(self, run_id: str) -> dict:
        """{'waiting': request or None, 'state': saved state}"""
        snapshot = self._graph.get_state(self._config(run_id))
        if not snapshot.values:
            raise KeyError(f"No run called {run_id}")
        return {
            "waiting": snapshot.interrupts[0].value if snapshot.interrupts else None,
            "state": snapshot.values,
            "next": snapshot.next[0] if snapshot.next else None,
        }

    def start(self, run_id: str, report: str, now: int) -> dict:
        if not report.strip():
            raise ValueError("The report is empty")
        if not 0 <= now < len(self._uni.slots):
            raise ValueError("The exam period is over")
        if self._graph.get_state(self._config(run_id)).values:
            raise ValueError(f"Run {run_id} already exists")
        return self._go(run_id, {"run_id": run_id, "report": report, "now": now, "trace": []})

    def answer(self, run_id: str, reply) -> dict:
        if self.view(run_id)["waiting"] is None:
            raise ValueError("This run is not waiting for an answer")
        return self._go(run_id, Command(resume={"reply": reply}))

    def resume(self, run_id: str) -> dict:
        """Continue a run that stopped because of a crash or because Gemini was unavailable."""
        view = self.view(run_id)
        if view["waiting"] is not None or view["state"].get("status"):
            return view
        return self._go(run_id, None)
