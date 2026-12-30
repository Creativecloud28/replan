/** The landing page replay: one recorded live Gemini run, step by step, with its exam moves animated. */
import { h, plural } from "../lib/dom.js";
import { when } from "./trace.js";

const DAYS = ["Wed", "Thu", "Fri"]; // the days the recorded repair touches
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const wait = (ms) => new Promise((done) => setTimeout(done, still() ? 0 : ms));

/** Each agent's own answer from the recorded run. */
const answerOf = (hero, agent) => hero.events.find((e) => e.agent === agent && e.event === "answer")?.answer;
const callOf = (hero, agent) => hero.events.find((e) => e.agent === agent && e.event === "call");
const eventOf = (hero, agent, event) => hero.events.find((e) => e.agent === agent && e.event === event);

function grid(world) {
  const slots = world.slots.filter((s) => DAYS.includes(s.day));
  const cells = new Map();
  const at = {};
  for (const [exam, b] of Object.entries(world.timetable)) at[`${b.hall}|${b.slot}`] = exam;
  const view = h("div", { className: "rp-grid", role: "img", ariaLabel: "The exam timetable for Wednesday to Friday" },
    h("span", {}),
    DAYS.map((d) => h("span", { className: "rp-day" }, d)),
    world.halls.flatMap((hall) => [
      h("span", { className: "rp-hall" }, hall.name),
      ...DAYS.map((d) => h("span", { className: "rp-cells" }, slots.filter((s) => s.day === d).map((s) => {
        const cell = h("span", { className: "rp-cell" });
        const exam = at[`${hall.id}|${s.id}`];
        if (exam) { const tile = h("i", { className: "rp-tile", title: `${exam}: ${world.exams[exam].title}` }, exam.replace(/\d+$/, "")); tile.dataset.exam = exam; cell.append(tile); }
        cells.set(`${hall.id}|${s.id}`, cell);
        return cell;
      }))),
    ]));
  return { view, cells };
}

/** Move a tile to its new cell, sliding it there. */
function slide(tile, to) {
  const first = tile.getBoundingClientRect();
  to.append(tile);
  if (still()) return;
  const last = tile.getBoundingClientRect();
  tile.animate([{ transform: `translate(${first.left - last.left}px, ${first.top - last.top}px)`, zIndex: 3 }, { transform: "none", zIndex: 3 }],
    { duration: 900, easing: "cubic-bezier(.2, .8, .2, 1)" });
}

/** Moves in an order where each lands in a cell that is free by then. */
export function ordered(moves) {
  const left = [...moves], done = [];
  while (left.length) {
    const n = left.findIndex((m) => !left.some((o) => o !== m && o.from.hall === m.to.hall && o.from.slot === m.to.slot));
    done.push(...left.splice(n < 0 ? 0 : n, 1));
  }
  return done;
}

export function replay({ world, hero, onRuns }) {
  const hall = (id) => world.halls.find((x) => x.id === id)?.name || id;
  const intake = answerOf(hero, "intake"), impact = answerOf(hero, "impact"), explain = answerOf(hero, "explainer");
  const affected = eventOf(hero, "timetable", "affected"), solved = eventOf(hero, "solver", "solved"), passed = eventOf(hero, "checker", "passed");
  const secs = (agent) => `${callOf(hero, agent)?.seconds ?? "–"} s`;

  const typed = h("span", { className: "rp-typed" });
  const log = h("ol", { className: "rp-log", ariaLive: "polite" });
  const { view: table, cells } = grid(world);
  const clock = h("strong", {}, "0.0 s"), cost = h("strong", {}, "$0.0000"), earlier = h("strong", {}, "–");
  const again = h("button", { type: "button", className: "rp-again", hidden: true }, "Replay");
  const status = h("span", { className: "rp-status" }, "Replaying");

  const lines = [
    ["intake", "AI", "Intake agent", secs("intake"), () => intake.closures.flatMap((c) => [h("b", {}, `${hall(c.hall)} closed `), when(world, c.slots), h("q", {}, c.quote)])],
    ["code", "</>", "Impact finder", "code", () => [h("b", {}, `${plural(affected.exams, "exam")}, ${affected.students} students `), "hit by the closure"]],
    ["impact", "AI", "Impact agent", secs("impact"), () => [h("span", { className: `sev ${impact.severity}` }, impact.severity), ` Protect ${impact.priority.join(" then ")} first`]],
    ["solver", "∑", "CP-SAT solver", `${solved.seconds} s`, () => [h("b", {}, `${plural(solved.plans, "clash-free repair")} `), "found, least disruptive first"]],
    ["checker", "✓", "Independent checker", "code", () => [h("b", {}, `All ${passed.plans} re-checked `), "against every rule, by separate code"]],
    ["explainer", "AI", "Explainer agent", secs("explainer"), () => [h("b", {}, `Recommends option ${explain.recommended_option}. `), explain.reason]],
    ["person", "●", "A person", "", () => [h("b", {}, "Approves or rejects. "), "Nothing is saved until then."]],
  ];

  const tiles = () => [...table.querySelectorAll(".rp-tile")];
  const closed = new Set(hero.closed.map(([hall, slot]) => `${hall}|${slot}`));
  let original = new Map();

  function reset() {
    for (const [cell, tile] of original) cell.append(tile);
    tiles().forEach((t) => t.classList.remove("hit", "moved"));
    cells.forEach((c) => c.classList.remove("rp-shut"));
    log.replaceChildren(); typed.textContent = "";
    clock.textContent = "0.0 s"; cost.textContent = "$0.0000"; earlier.textContent = "–";
    status.textContent = "Replaying"; status.className = "rp-status"; again.hidden = true;
  }

  async function step([kind, mark, who, took, body]) {
    const li = h("li", { className: `rp-line k-${kind}` },
      h("span", { className: `rp-mark k-${kind}`, ariaHidden: "true" }, mark),
      h("div", {}, h("p", { className: "rp-who" }, who, took && h("span", {}, took)), h("p", { className: "rp-what" }, body())));
    log.append(li);
    await wait(60);
    li.classList.add("in");
  }

  let running = false;
  async function play() {
    if (running) return;
    running = true;
    reset();
    for (const ch of hero.report) { typed.textContent += ch; await wait(38); }
    await wait(500);
    const spent = (n) => { cost.textContent = `$${(hero.events.filter((e) => e.event === "call").slice(0, n).reduce((a, e) => a + e.dollars, 0)).toFixed(4)}`; };
    const ai = (n) => { clock.textContent = `${hero.events.filter((e) => e.event === "call").slice(0, n).reduce((a, e) => a + e.seconds, 0).toFixed(1)} s`; };

    await step(lines[0]); ai(1); spent(1);
    for (const key of closed) cells.get(key)?.classList.add("rp-shut");
    await wait(1300);
    await step(lines[1]);
    tiles().forEach((t) => { const cell = t.parentElement; if ([...cells].some(([k, c]) => c === cell && closed.has(k))) t.classList.add("hit"); });
    await wait(1200);
    await step(lines[2]); ai(2); spent(2);
    await wait(1300);
    await step(lines[3]);
    await wait(600);
    for (const m of ordered(hero.moves)) {
      const tile = table.querySelector(`.rp-tile[data-exam="${m.exam}"]`);
      const to = cells.get(`${m.to.hall}|${m.to.slot}`);
      if (tile && to) { tile.classList.remove("hit"); tile.classList.add("moved"); slide(tile, to); await wait(700); }
    }
    earlier.textContent = String(hero.students_earlier);
    await wait(500);
    await step(lines[4]);
    await wait(1100);
    await step(lines[5]); ai(3); spent(3);
    await wait(1100);
    await step(lines[6]);
    status.textContent = "Waiting for a person"; status.className = "rp-status waiting";
    again.hidden = false;
    running = false;
  }
  again.addEventListener("click", play);

  const root = h("figure", { className: "replay card" },
    h("div", { className: "rp-bar" },
      h("span", { className: "dots", ariaHidden: "true" }, h("i"), h("i"), h("i")),
      h("span", { className: "rp-title" }, "Recorded live run · ", h("code", {}, hero.model)),
      status, again),
    h("div", { className: "rp-report" }, h("span", { className: "rp-tag" }, "Incident report, typed as received"), h("p", {}, "“", typed, "”")),
    h("div", { className: "rp-body" }, log, h("div", { className: "rp-side" }, table,
      h("div", { className: "rp-legend" }, h("span", { className: "legend bad" }, "Hall closed"), h("span", { className: "legend good" }, "Moved by the repair")),
      h("dl", { className: "rp-meters" },
        h("div", {}, h("dt", {}, "AI time"), h("dd", {}, clock)),
        h("div", {}, h("dt", {}, "AI cost"), h("dd", {}, cost)),
        h("div", {}, h("dt", {}, "Moved earlier"), h("dd", {}, earlier))))),
    h("figcaption", {},
      `Incident ${hero.run} from the committed evaluation, replayed with each agent's own words from ${hero.source}. The exam moves are the solver's option ${hero.option} for the same closure, checked again by the independent checker. `,
      h("button", { type: "button", className: "rp-src" }, "Read all 30 recorded runs")));
  root.querySelector(".rp-src").addEventListener("click", onRuns);

  // Start when the replay is on screen, once the timetable has its tiles.
  requestAnimationFrame(() => {
    original = new Map(tiles().map((t) => [t.parentElement, t]));
    const seen = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { seen.disconnect(); play(); } }, { threshold: .3 });
    seen.observe(root);
  });
  return root;
}
