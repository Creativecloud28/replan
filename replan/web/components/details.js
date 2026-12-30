/** Everything technical, one click away and closed until asked for. */
import { h, plural } from "../lib/dom.js";
import { cost } from "../lib/options.js";
import { newPlace } from "../lib/words.js";
import { drawTrace } from "./trace.js";

const $ = (id) => document.getElementById(id);
const moves = (changes) => h("ul", {}, changes.map((c) => h("li", {}, h("strong", {}, c.exam), ` ${c.title}: ${newPlace(c)}`)));

/** Why the AI suggests what it does, for the option being looked at. */
function why({ world, run, picked }) {
  const w = run?.waiting;
  if (w?.type === "plan") {
    const o = w.options[picked];
    return [h("p", {}, w.impact.summary), h("p", {}, `${w.summary} ${w.reason}`),
      h("h3", {}, "What the picked option changes"), o.changes.length ? moves(o.changes) : h("p", {}, "Only invigilators change."),
      h("p", {}, `${cost(o)}.`),
      o.exams_with_only_staff_changes > 0 && h("p", {}, `${plural(o.exams_with_only_staff_changes, "exam")} only change staff.`),
      !o.proven_least_disruptive && h("p", {}, "The solver ran out of time on this one. It breaks no rules, but a less disruptive version may exist."),
      w.relaxed.length > 0 && h("p", {}, `Rule bent with approval: ${w.relaxed.map((id) => world.rules[id] || id).join("; ")}`)];
  }
  if (w?.type === "tradeoff") return [h("p", {}, w.reason), w.downside && h("p", {}, `Downside: ${w.downside}`),
    h("h3", {}, "What the picked choice changes"), moves(w.choices[picked].changes)];
  if (run?.error) return [h("p", {}, run.error)];
  return [];
}

export function drawDetails(state) {
  const { world, run } = state;
  const reasons = why(state).filter(Boolean);
  $("why").hidden = !reasons.length;
  $("why-text").replaceChildren(...reasons);

  const spent = run?.dollars ? ` Cost so far: $${run.dollars.toFixed(4)}.` : "";
  const switched = run?.events.some((e) => e.event === "switched");
  $("runmode").textContent = !run ? "Nothing has run yet. Every AI answer, check and recovery is listed here."
    : !run.ai ? "" : run.ai.mode === "live" ? `Live run: ${run.events.findLast((e) => e.event === "switched")?.to || state.world.provider || "the AI"} is answering.${spent}`
      : `${switched ? "This run switched to practice mode" : "Practice run"}: keyword rules, no AI.${spent}`;
  if (run) drawTrace($("trace"), state); else { $("trace").replaceChildren(); $("trace").dataset.key = ""; }

  $("versions").replaceChildren(...world.history.map((v) => h("li", {}, `${v.version}. ${v.label}`)));
  $("undo").disabled = !world.can_undo || Boolean(run?.running);
  $("breakit").disabled = Boolean(run?.running);
}

export function takeFaults() {
  const boxes = [...document.querySelectorAll("#faults input:checked")];
  boxes.forEach((b) => { b.checked = false; });
  return boxes.map((b) => b.value);
}
