/** Everything technical, one click away and closed until asked for. */
import { api } from "../lib/api.js";
import { h, plural } from "../lib/dom.js";
import { cost } from "../lib/options.js";
import { checkSeals, savedAt, shortSeal } from "../lib/seals.js";
import { newPlace } from "../lib/words.js";
import { act } from "./buttons.js";
import { drawTrace } from "./trace.js";

const $ = (id) => document.getElementById(id);
const moves = (world, changes) => h("ul", {}, changes.map((c) => h("li", {}, h("strong", {}, c.exam), ` ${c.title}: ${newPlace(world, c)}`)));

/** Why the AI suggests what it does, for the option being looked at. */
function why({ world, run, picked }) {
  const w = run?.waiting;
  if (w?.type === "plan") {
    const o = w.options[picked];
    return [h("p", {}, w.impact.summary), h("p", {}, `${w.summary} ${w.reason}`),
      h("h3", {}, "What the picked option changes"), o.changes.length ? moves(world, o.changes) : h("p", {}, "Only invigilators change."),
      h("p", {}, `${cost(o)}.`),
      o.exams_with_only_staff_changes > 0 && h("p", {}, `${plural(o.exams_with_only_staff_changes, "exam")} only change staff.`),
      !o.proven_least_disruptive && h("p", {}, "The solver ran out of time on this one. It breaks no rules, but a less disruptive version may exist."),
      w.relaxed.length > 0 && h("p", {}, `Rule bent with approval: ${w.relaxed.map((id) => world.rules[id] || id).join("; ")}`)];
  }
  if (w?.type === "tradeoff") return [h("p", {}, w.reason), w.downside && h("p", {}, `Downside: ${w.downside}`),
    h("h3", {}, "What the picked choice changes"), moves(world, w.choices[picked].changes)];
  if (run?.error) return [h("p", {}, run.error)];
  return [];
}

let world = null; // what the page shows now, for the seals to be checked against

/** The saved versions, each with its time and seal. Redrawn only when they change, so a seal can be selected and a verdict read. */
function drawVersions() {
  const { history } = world, key = JSON.stringify(history);
  if ($("versions").dataset.key === key) return;
  $("versions").dataset.key = key;
  $("versions").replaceChildren(...history.map((v) => h("li", {}, `${v.version}. ${v.label}`,
    h("p", { className: "sealed" }, v.seal ? [h("time", { dateTime: v.at }, savedAt(v.at)), h("span", {}, "Seal ", h("code", { title: v.seal }, shortSeal(v.seal)))]
      : history.some((x) => x.seal && x.version < v.version) ? "No seal" : "Saved before sealing began"))));
  const newest = history[0];
  $("newest-seal").hidden = !newest.seal;
  if (newest.seal) $("newest-seal").replaceChildren("To be sure later, note this on paper or in an email: ", h("strong", {}, `version ${newest.version}, seal `, h("code", {}, shortSeal(newest.seal))),
    `. Someone with full control of the database could redo every seal here, but not your note. If version ${newest.version} ever shows a different seal, or is gone, the record was replaced.`);
  $("seal-verdict").textContent = "";
}

$("check-seals").addEventListener("click", () => act($("check-seals"), async () => {
  const verdict = $("seal-verdict"), key = $("versions").dataset.key;
  verdict.textContent = "";
  // Shown here, because the page's usual message would be behind this panel.
  const { state, text } = await api("/api/history").then((records) => checkSeals(records, world)).catch((error) => ({ state: "unsure", text: error.message }));
  if ($("versions").dataset.key !== key) return; // a new version was saved meanwhile
  verdict.dataset.state = state;
  verdict.textContent = text;
}));

export function drawDetails(state) {
  const { run } = state;
  world = state.world;
  const reasons = why(state).filter(Boolean);
  $("why").hidden = !reasons.length;
  $("why-text").replaceChildren(...reasons);

  const spent = run?.dollars ? ` Cost so far: $${run.dollars.toFixed(4)}.` : "";
  const switched = run?.events.some((e) => e.event === "switched");
  $("runmode").textContent = !run ? "Nothing has run yet. Every AI answer, check and recovery is listed here."
    : !run.ai ? "" : run.ai.mode === "live" ? `Live run: ${run.events.findLast((e) => e.event === "switched")?.to || state.world.provider || "the AI"} is answering.${spent}`
      : `${switched ? "This run switched to practice mode" : "Practice run"}: keyword rules, no AI.${spent}`;
  if (run) drawTrace($("trace"), state); else { $("trace").replaceChildren(); $("trace").dataset.key = ""; }

  drawVersions();
  $("undo").disabled = !world.can_undo || Boolean(run?.running);
  $("breakit").disabled = Boolean(run?.running);
}

export function takeFaults() {
  const boxes = [...document.querySelectorAll("#faults input:checked")];
  boxes.forEach((b) => { b.checked = false; });
  return boxes.map((b) => b.value);
}
