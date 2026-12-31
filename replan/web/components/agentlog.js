/** What each agent and each piece of code said, step by step, as a run reaches them. Everything shown
 *  comes from the run's own events. The live screen and the home page replay both use it. */
import { h, plural } from "../lib/dom.js";
import { limitWords, problemWords, when } from "../lib/words.js";

const last = (es, agent, event) => es.findLast((e) => e.agent === agent && e.event === event);
const answered = (agent) => (es) => es.some((e) => e.agent === agent && ["answer", "fallback"].includes(e.event));
const hallName = (world, id) => world.halls.find((x) => x.id === id)?.name || id;
const rule = (world, id) => world.rules[id] || id;
const say = (...parts) => h("p", {}, ...parts);
const strong = (text) => h("strong", {}, text);

function intake(es, world) {
  const a = last(es, "intake", "answer")?.answer;
  if (!a) return [];
  if (a.question) return [say(strong("Too unclear to act on, so it asks: "), a.question)];
  const quotes = [...new Set([...a.closures, ...a.absences].map((x) => x.quote))];
  return [...a.closures.map((c) => say(strong(`${hallName(world, c.hall)} closed`), ` ${when(world, c.slots)}`)),
    ...a.absences.map((x) => say(strong(`${world.invigilators[x.invigilator] || x.invigilator} away`), ` ${when(world, x.slots)}`)),
    quotes.length > 0 && h("p", { className: "lg-quote" }, "Its evidence: ", quotes.map((q) => h("q", {}, q)))];
}

/** Whether the second agent agrees with the first. */
function reviewer(es, world) {
  const a = last(es, "reviewer", "answer")?.answer;
  if (!a) return [];
  if (!a.problems.length) return [say(strong("Agrees. "), "It read the report too and found nothing missing or wrong.")];
  return [...a.problems.map((p) => say(strong("Objects. "), `${problemWords(world, p)}. `, h("q", {}, p.quote))),
    es.some((e) => e.event === "disputed") && say("They still disagree, so you decide."),
    es.some((e) => e.event === "larger") && say("That adds to what was recorded, so you confirm it.")];
}

/** What the same agent made of an objection. */
function heard(es, world) {
  const a = last(es, "intake", "answer")?.answer;
  if (!a) return [];
  return a.question ? [say(strong("No limit in that, so it asks: "), a.question)] : a.limits.map((x) => say(strong(limitWords(world, x))));
}

function impact(es) {
  const a = last(es, "impact", "answer")?.answer;
  return a ? [say(h("span", { className: `sev ${a.severity}` }, `${a.severity} severity`), a.priority.length ? ` Protect ${a.priority.slice(0, 4).join(", then ")} first.` : "")] : [];
}

function solver(es, world) {
  const none = last(es, "solver", "conflict"), found = last(es, "solver", "solved");
  return [none && say(strong("No valid timetable. "), none.possible ? `These rules collide: ${none.rules.map((r) => rule(world, r)).join("; ")}.` : "Not even with every flexible rule relaxed."),
    found && say(strong(`${plural(found.plans, "clash-free repair")} `), "found, least disruptive first.")];
}

function negotiator(es, world) {
  const a = last(es, "negotiator", "answer")?.answer;
  const tests = es.filter((e) => e.event === "tool").map((e) => h("li", { className: e.output?.possible ? "yes" : "no" },
    `${(e.input?.rules || []).map((r) => rule(world, r)).join(", and ")}: ${e.output?.possible ? `works, ${plural(e.output.students_with_new_time, "student")} get a new time` : "still no timetable"}`));
  return [tests.length > 0 && say("Asked the solver to test bending:"), tests.length > 0 && h("ul", { className: "lg-tests" }, tests),
    a && say(strong(`Suggests: ${a.relax.map((r) => rule(world, r)).join(", and ")}. `), a.reason)];
}

function explainer(es) {
  const a = last(es, "explainer", "answer")?.answer;
  return a?.recommended_option ? [say(strong(`Recommends option ${a.recommended_option}. `), a.reason)] : [];
}

const objects = (es) => Boolean(last(es, "reviewer", "answer")?.answer.problems.length);
/** The intake agent speaks before the reviewer, and again after it if the reviewer objects. */
const before = (es) => { const n = es.findIndex((e) => e.agent === "reviewer"); return n < 0 ? es : es.slice(0, n); };
const after = (es) => es.slice(es.findLastIndex((e) => e.agent === "reviewer" && e.event === "answer") + 1);

/** `again` steps run once more after an objection, and then show only the latest round. */
const STEPS = [
  { id: "filter", name: "Order filter", kind: "code", working: "", done: () => true,
    body: (es) => { const r = last(es, "filter", "removed"); return r ? [say(strong("Cut from the report. "), "This was written to a computer, so it isn't evidence:"), h("p", { className: "lg-quote" }, r.text.flatMap((t) => [h("q", {}, t), " "]))] : []; } },
  { id: "intake", name: "Intake agent", kind: "ai", of: before, working: "Reading the report", done: answered("intake"), body: intake },
  { id: "reviewer", name: "Reviewer agent", kind: "ai", working: "Reading the report too, to check the first agent", done: answered("reviewer"), body: reviewer },
  { id: "reread", by: "intake", of: after, name: "Intake agent", kind: "ai", working: "Reading the report again", done: answered("intake"), body: intake },
  { id: "timetable", name: "Impact finder", kind: "code", working: "Looking up who is affected", done: (es) => es.some((e) => e.event === "affected"),
    body: (es) => { const a = last(es, "timetable", "affected"); return a ? [say(strong(`${plural(a.exams, "exam")}, ${plural(a.students, "student")} `), "hit.")] : []; } },
  { id: "impact", name: "Impact agent", kind: "ai", working: "Judging how serious it is", done: answered("impact"), body: impact },
  { id: "objected", name: "You objected", kind: "you", again: true, working: "", done: () => true, body: (es) => [say(h("q", {}, last(es, "you", "objected").said))] },
  { id: "heard", by: "intake", name: "Intake agent", kind: "ai", again: true, working: "Turning that into limits", done: answered("intake"), body: heard },
  { id: "solver", again: true, name: "Constraint solver", kind: "code", working: "Searching for clash-free repairs", done: (es) => es.some((e) => ["solved", "conflict"].includes(e.event)), body: solver },
  { id: "negotiator", again: true, name: "Negotiator agent", kind: "ai", working: "Testing which rule could bend", done: answered("negotiator"), body: negotiator },
  { id: "checker", again: true, name: "Independent checker", kind: "code", working: "Checking every rule again", done: (es) => es.some((e) => e.event === "passed"),
    body: (es) => { const p = last(es, "checker", "passed"); return p ? [say(strong(`${p.plans} of ${p.plans} passed `), "a second check by separate code.")] : []; } },
  { id: "explainer", again: true, name: "Explainer agent", kind: "ai", working: "Comparing the options", done: answered("explainer"), body: explainer },
  { id: "you", name: "You", kind: "you", working: "", done: (es, run) => Boolean(run.status), body: () => [] },
];
const WHO = { ai: "AI", code: "Code", you: "You" };

/** Did keyword rules answer this step, or will they? Then it may not be tagged as AI. */
const byRules = (calls, run) => calls.length ? calls.at(-1).model.startsWith("practice") : Boolean(run.ai && run.ai.mode !== "live");

/** Failures on the way to an answer, in a line. */
function recovery(es, step) {
  const mine = es.filter((e) => e.agent === (step.by || step.id)), has = (event) => mine.some((e) => e.event === event);
  if (has("fallback")) return step.id === "reviewer" ? "No usable answer came, so the first reading was not checked. Look at it before you approve." : "No usable answer came, so plain code did this step.";
  if (has("misread")) return "You broke it on purpose: a mistake was planted in this answer.";
  return [has("model_failed") && "A model failed and the next one took over.", has("rejected") && "Code rejected a bad answer, so it was asked again."].filter(Boolean).join(" ");
}

export function agentLog({ recorded = false } = {}) {
  const list = h("ol", { className: "log", ariaLabel: "What each step said" });
  const drawn = new Map(); // so a step someone has opened isn't rebuilt while they read it

  function update(run, world) {
    const all = run.events || [], waiting = run.waiting?.type;
    const first = all.findIndex((e) => e.event === "objected"), objected = first >= 0;
    const opening = objected ? all.slice(0, first) : all, round = objected ? all.slice(all.findLastIndex((e) => e.event === "objected")) : all;
    const eventsOf = (s) => s.of ? s.of(opening) : s.again ? round : opening;
    // Runs recorded before there was a reviewer have none.
    const unreviewed = !opening.some((e) => e.agent === "reviewer") && (recorded || opening.some((e) => e.event === "affected"));
    const negotiating = run.next === "negotiate" || waiting === "tradeoff" || round.some((e) => e.event === "conflict" || e.agent === "negotiator");
    const steps = STEPS.filter((s) => (s.id !== "filter" || opening.some((e) => e.agent === "filter")) && (s.id !== "negotiator" || negotiating) && !(s.id === "reviewer" && unreviewed) && (s.id !== "reread" || objects(opening)) && (objected || !["objected", "heard"].includes(s.id))
      && !(objected && waiting === "plan" && s.again && !s.done(round, run))); // an objection that led nowhere stops early
    const done = steps.map((s) => s.done(eventsOf(s), run) && !(waiting === "question" && s.id === (objects(opening) ? "reread" : "intake")));
    const stopped = !run.running && !waiting && !run.status;
    let active = done.indexOf(false);
    if (waiting === "plan" || waiting === "tradeoff") active = steps.length - 1;
    const rows = steps.map((s, n) => {
      const state = done[n] ? "done" : n !== active ? "todo" : stopped ? "stopped" : waiting ? "waiting" : "active";
      const es = eventsOf(s), mine = es.filter((e) => e.agent === (s.by || s.id));
      const calls = mine.filter((e) => e.event === "call"), solved = mine.filter((e) => e.seconds !== undefined && e.event !== "call");
      const key = JSON.stringify([state, run.ai?.mode, es.filter((e) => e.agent === (s.by || s.id) || e.event === "tool" || e.event === "objected").map((e) => e.id), waiting]);
      if (drawn.get(s.id)?.key === key) return drawn.get(s.id).row;
      const seconds = [...calls, ...solved].reduce((sum, e) => sum + (e.seconds || 0), 0);
      const answer = s.kind === "ai" && last(es, s.by || s.id, "answer")?.answer, recovered = recovery(es, s);
      const now = state === "active" ? s.working : state === "stopped" ? "Stopped here. Nothing is lost." : s.id === "you" ? (state === "waiting" ? "Nothing changes until you approve." : state === "done" ? "Decided." : "Approve or reject.") : "";
      const rules = s.kind === "ai" && byRules(calls, run);
      const row = h("li", { className: `lg ${rules ? "rules" : s.kind} ${state}` },
        h("span", { className: "lg-who" }, rules ? "Rules" : WHO[s.kind]),
        h("div", {},
          h("p", { className: "lg-name" }, s.name, seconds > 0 && h("small", {}, `${seconds.toFixed(1)} s`)),
          now && h("p", { className: "lg-now" }, now),
          state !== "todo" && s.body(es, world),
          recovered && h("p", { className: "lg-saved" }, recovered),
          answer && h("details", {}, h("summary", {}, "Read its full answer"),
            h("p", { className: "lg-by" }, [...new Set(calls.map((c) => c.model?.startsWith("practice") ? "keyword rules, not AI" : c.model))].join(", ")),
            h("pre", {}, JSON.stringify(answer, null, 2)))));
      if (["active", "waiting"].includes(state)) row.ariaCurrent = "step";
      drawn.set(s.id, { key, row });
      return row;
    });
    if (rows.length !== list.children.length || rows.some((row, n) => row !== list.children[n])) list.replaceChildren(...rows);
  }
  return { view: list, update };
}
