/** The steps a repair goes through, lit up as the run reaches them. Everything shown comes from the run's own events. */
import { h } from "../lib/dom.js";

const STEPS = [
  { id: "intake", name: "Intake agent", job: "Reads the report", kind: "agent", done: (es) => es.some((e) => e.agent === "intake" && ["answer", "fallback"].includes(e.event)) },
  { id: "impact", name: "Impact agent", job: "Judges who is hit", kind: "agent", done: (es) => es.some((e) => e.agent === "impact" && ["answer", "fallback"].includes(e.event)) },
  { id: "solver", name: "Solver", job: "Finds clash-free repairs", kind: "solver", done: (es) => es.some((e) => ["solved", "conflict"].includes(e.event)) },
  { id: "negotiator", name: "Negotiator agent", job: "Tests which rule could bend", kind: "agent", optional: true, done: (es) => es.some((e) => e.agent === "negotiator" && ["answer", "fallback"].includes(e.event)) },
  { id: "checker", name: "Checker", job: "Verifies every plan again", kind: "code", done: (es) => es.some((e) => e.event === "passed") },
  { id: "explainer", name: "Explainer agent", job: "Compares the options", kind: "agent", done: (es) => es.some((e) => e.agent === "explainer" && ["answer", "fallback"].includes(e.event)) },
  { id: "you", name: "You", job: "Approve or reject", kind: "person", done: (es, run) => Boolean(run.status) },
];

const MARK = { agent: "AI", solver: "∑", code: "✓", person: "●" };

export function pipeline() {
  const list = h("ol", { className: "pipeline", ariaLabel: "Repair steps" });
  let key = "";

  function update(run) {
    const es = run.events || [];
    const negotiating = run.next === "negotiate" || run.waiting?.type === "tradeoff" || es.some((e) => e.event === "conflict" || e.agent === "negotiator");
    const steps = STEPS.filter((s) => !s.optional || negotiating);
    const done = steps.map((s) => s.done(es, run));
    const waiting = run.waiting?.type;
    const stopped = !run.running && !waiting && !run.status;
    let active = done.indexOf(false);
    if (waiting === "question") active = 0;
    if (waiting === "plan" || waiting === "tradeoff") active = steps.length - 1;
    const recovered = (s) => es.some((e) => e.agent === s.id && ["rejected", "model_failed", "fallback"].includes(e.event));
    const states = steps.map((s, n) => done[n] && !(waiting === "question" && n === 0) ? "done" : n === active ? (stopped ? "stopped" : waiting ? "waiting" : "active") : "todo");
    const k = JSON.stringify([steps.map((s) => s.id), states, steps.map(recovered)]);
    if (k === key) return;
    key = k;
    list.replaceChildren(...steps.map((s, n) => {
      const li = h("li", { className: `step ${states[n]} ${s.kind}` },
        h("span", { className: "dot", ariaHidden: "true" }, states[n] === "done" ? "✓" : MARK[s.kind]),
        h("span", { className: "text" }, h("b", {}, s.name), h("small", {}, states[n] === "waiting" ? (s.id === "you" ? "Waiting for you" : "Needs an answer") : states[n] === "stopped" ? "Stopped, nothing lost" : s.job)),
        recovered(s) && h("em", { className: "tag" }, "recovered"));
      if (states[n] === "active" || states[n] === "waiting") li.ariaCurrent = "step";
      return li;
    }));
  }
  return { view: list, update };
}
