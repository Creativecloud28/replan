/** The home page replay: one recorded live Gemini run, its own events fed back in order. */
import { calm, h } from "../lib/dom.js";
import { ordered } from "../lib/moves.js";
import { agentLog } from "./agentlog.js";
import { week } from "./week.js";

const DAYS = ["Wed", "Thu", "Fri"]; // the days the recorded repair touches
const wait = (ms) => new Promise((done) => setTimeout(done, calm() ? 0 : ms));
/** How long each step stays the newest one, and which step comes next. */
const PACE = { intake: [1500, "assess"], timetable: [1000, "assess"], impact: [1400, "solve"], solver: [900, "compare"], checker: [1100, "compare"], explainer: [900, "approve"] };

export function replay({ world, hero, original, onRuns }) {
  const calls = hero.events.filter((e) => e.event === "call");
  const slot = h("div", { className: "rp-map" }), logSlot = h("div", { className: "rp-log" });
  const again = h("button", { type: "button", className: "rp-again" }, "Play it again");
  const note = h("p", { className: "rp-note", ariaLive: "polite" });
  let playing = false;

  async function play() {
    if (playing) return;
    playing = true; again.disabled = true;
    const log = agentLog({ recorded: true }), map = week({ world, timetable: original, days: DAYS, labels: true, summary: `The Great Hall closes on Wednesday, and ${hero.moves.length} exams move` });
    logSlot.replaceChildren(log.view); slot.replaceChildren(map.view);
    const run = { events: [], running: true, waiting: null, next: "intake" };
    note.textContent = "Exam week, as planned";
    log.update(run, world);
    await wait(1100);
    const order = [...new Set(hero.events.map((e) => e.agent))];
    for (const agent of order) {
      run.events = [...run.events, ...hero.events.filter((e) => e.agent === agent)];
      if (agent === "explainer") Object.assign(run, { running: false, waiting: { type: "plan" } });
      log.update(run, world);
      if (agent === "intake") { map.close(hero.closed); note.textContent = "The Great Hall is closed all day Wednesday"; }
      if (agent === "timetable") { map.hit(); note.textContent = "Two exams have lost their room"; }
      if (agent === "solver") {
        await wait(400);
        for (const m of ordered(hero.moves)) { map.move(m.exam, m.to); note.textContent = `${m.title} moves`; await wait(1000); }
        note.textContent = `${hero.moves.length} exams moved. No clashes.`;
      }
      await wait(PACE[agent]?.[0] ?? 900);
    }
    playing = false; again.disabled = false;
  }
  again.addEventListener("click", play);
  const more = h("button", { type: "button", className: "text" }, "Read all 30 recorded runs");
  more.addEventListener("click", onRuns);

  const root = h("div", { className: "replay" }, logSlot,
    h("div", { className: "rp-side" }, h("div", { className: "sheet" }, note, slot),
      h("p", { className: "fine" }, `A recording of ${hero.model}: ${hero.ai_seconds} seconds of AI, $${hero.dollars.toFixed(4)}, ${calls.length} calls. Each agent's words are unchanged from ${hero.source}. The recording kept the answers but not the moves, so those are the same solver's option ${hero.option} for this closure, checked again.`),
      h("p", { className: "rp-act" }, again, more)));
  const seen = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { seen.disconnect(); play(); } }, { threshold: .15 });
  seen.observe(root);
  return root;
}
