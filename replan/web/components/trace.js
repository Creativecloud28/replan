/** Every step of a run: what each agent concluded, what was rejected, and how it recovered. */
import { h, plural } from "../lib/dom.js";
import { limitWords, problemWords, when, WORKING } from "../lib/words.js";

let world, run;
const rule = (id) => world.rules[id] || id;

/** Google's error text is long and technical, so say what it means. */
function reason(why) {
  if (/insufficient_quota/.test(why)) return "the account has no credit left";
  if (/^error 429/.test(why)) return "quota used up for now";
  if (/^error 5/.test(why)) return "Google says it is overloaded";
  if (/timeout/i.test(why)) return "timed out";
  return why.split(": ")[0];
}

const quoted = (text) => h("q", {}, text);
const line = (...parts) => h("p", {}, ...parts);

/** What an agent concluded, laid out from its own validated answer. The words are the agent's. */
function conclusion(e) {
  const a = e.answer;
  if (e.agent === "intake") {
    if (a.question) return [line(h("strong", {}, "Too unclear to act on, so it asked: "), quoted(a.question))];
    if (a.limits) return a.limits.map((x) => line(h("strong", {}, `${limitWords(world, x)}. `), "Evidence: ", quoted(x.quote)));
    return [...a.closures.map((c) => [world.halls.find((x) => x.id === c.hall)?.name || c.hall, "closed", c]),
      ...a.absences.map((x) => [world.invigilators[x.invigilator] || x.invigilator, "away", x])]
      .map(([name, state, item]) => line(h("strong", {}, `${name} ${state}: `), `${when(world, item.slots)}. Evidence: `, quoted(item.quote)));
  }
  if (e.agent === "reviewer") return a.problems.length
    ? a.problems.map((p) => line(h("strong", {}, `Objects: ${problemWords(world, p)}. `), `${p.why} Evidence: `, quoted(p.quote)))
    : [line("Agrees with the intake agent's reading.")];
  if (e.agent === "impact") return [
    line(h("span", { className: `sev ${a.severity}` }, `${a.severity} severity`), " ", a.summary),
    line(h("strong", {}, "Most urgent first: "), a.priority.join(", "))];
  if (e.agent === "negotiator") return [
    line(h("strong", {}, "Recommends relaxing: "), a.relax.map(rule).join("; ")), line(a.reason),
    line(h("strong", {}, "Downside: "), a.downside)];
  if (a.notices) return [line(h("strong", {}, `Drafted ${plural(a.notices.length, "student notice")}. `), "Code checked each one for the right new time and hall.")];
  return [line(h("strong", {}, `Recommends option ${a.recommended_option}: `), a.reason), line(a.summary)];
}

const SAVES = {
  rejected: "an unusable answer was rejected, and this one passed the checks",
  model_failed: "a model failed, so the next one answered",
};

/** Trace entries as [body, kind]. Kind is "fail", "good" or "". */
function entry(e) {
  if (e.event === "answer") return [[
    e.recovered_from.length ? h("em", { className: "saved" }, `Recovered: ${e.recovered_from.map((x) => SAVES[x]).join("; ")}`) : null,
    ...conclusion(e)], ""];
  if (e.event === "rejected") {
    const text = e.simulated ? "You broke it on purpose: broken JSON stood in for the model's answer. Code rejected it, and the agent asked again."
      : `Answer rejected by code: ${e.why}`;
    return [[line(text), e.said ? h("details", {}, h("summary", {}, "Show the rejected answer"), h("pre", {}, e.said)) : null], "fail"];
  }
  const [text, fail] = describe(e);
  return [[text], fail ? "fail" : ["resumed", "switched"].includes(e.event) ? "good" : ""];
}

function describe(e) {
  // No Gemini model is involved in a practice reply, so the trace must not name one. Practice
  // runs from before this was recorded are the ones with no reason.
  const practice = e.model?.startsWith("practice") || (run.ai?.mode === "practice" && !run.ai.why);
  const model = practice ? "Practice reply" : e.model;
  const forced = e.simulated ? " because you broke it on purpose" : "";
  switch (e.event) {
    case "call": return [`${model} ${e.status === "requires_action" ? "asked the solver to test a rule" : e.status === "completed" ? "answered" : `stopped: ${e.status}`}`];
    case "model_failed": return [`${model} ${e.simulated ? "timed out" : "failed"}${forced}${e.simulated ? "" : `: ${reason(e.why)}`}. ${practice ? "Trying the backup." : "Moving to the next model."}`, true];
    case "waited": return [`Every model was busy, so it waited ${e.seconds} seconds and asked again`, true];
    case "misread": return ["You broke it on purpose: a mistake was planted in the next answer", true];
    case "removed": return [`Cut from the report, because it was written to a computer: ${e.text.map((t) => `“${t}”`).join(" ")}`, true];
    case "larger": return ["The objection adds to the record, so a person is asked to confirm it", true];
    case "disputed": return ["The two agents still disagree, so a person is asked", true];
    case "resolved": return ["The second reading settles every objection"];
    case "fallback": return [e.agent === "reviewer" ? "No usable answer, so the first reading was not checked" : `${/^No usable answer/.test(e.why) ? "Two unusable answers" : "No model available"}, so plain code took over this step`, true];
    case "resumed": return [`Picked up from saved progress after the run stopped. Next step: ${(WORKING[e.next] || "the last one").toLowerCase()}.`];
    case "switched": return [`${/^No (\w+) (?:model|key)/.exec(e.why || "")?.[1] || world.provider || "The AI"} could not be reached, so ${e.to ? `${e.to} took over` : "the run carried on in practice mode"}${e.why ? `. It said: ${e.why}` : ""}`, true];
    case "affected": return [`${plural(e.exams, "exam")} and ${plural(e.students, "student")} affected`];
    case "solved": return [`Found ${plural(e.plans, "valid repair")}`];
    case "conflict": return [e.possible ? `No valid timetable. In the way: ${e.rules.map(rule).join("; ")}` : "No valid timetable, even with every flexible rule relaxed", true];
    case "passed": return [`Independently confirmed ${plural(e.plans, "repair")}`];
    case "started": return ["Report received"];
    case "objected": return [`Objected: “${e.said}”`];
    case "saved": return [`Saved as version ${e.version}`];
    case "tool": {
      const rules = (e.input?.rules || []).map(rule).join("; ");
      const out = e.output || {};
      return [`Tested relaxing "${rules}": ${out.possible ? `works, ${plural(out.students_with_new_time, "student")} get a new time` : "no valid timetable"}`];
    }
    default: return [e.event];
  }
}

export function drawTrace(list, state) {
  ({ world, run } = state);
  if (!run?.events.length) return;
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  // Rebuilding would close a rejected answer someone is reading, so only draw what is new.
  const key = JSON.stringify([run.id, run.events.map((e) => e.id), run.ai]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  const items = [];
  run.events.forEach((e, n) => {
    // A reply and what came of it are one entry: who answered goes under the conclusion.
    const result = (x) => x && x.agent === e.agent && (x.event === "answer" || (x.event === "rejected" && !x.simulated));
    if (e.event === "call" && e.status !== "requires_action" && result(run.events[n + 1])) return;
    const before = run.events[n - 1];
    const by = result(e) && before?.event === "call" ? before : e;
    const [body, kind] = entry(e);
    const tokens = by.input_tokens ? `${by.input_tokens + (by.output_tokens || 0) + (by.thinking_tokens || 0)} tokens, ` : "";
    items.push(h("li", { className: kind },
      h("b", {}, e.agent[0].toUpperCase() + e.agent.slice(1)), h("div", {}, body),
      h("time", {}, by === e ? "" : h("span", {}, by.model.startsWith("practice") ? "keyword rules" : by.model),
        by.seconds === undefined ? "" : `${tokens}${by.seconds}s`)));
  });
  list.replaceChildren(...items);
  if (atEnd) list.scrollTop = list.scrollHeight;
}
