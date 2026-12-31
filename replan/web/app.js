/** Ties the screens together: what the server says, which screen is showing, and moving between them. */
import { act, link, mainButton, toast } from "./components/buttons.js";
import { drawDetails, takeFaults } from "./components/details.js";
import { repairMap } from "./components/week.js";
import { api } from "./lib/api.js";
import { planOptions, ruleOptions } from "./lib/options.js";
import { drawProgress } from "./lib/progress.js";
import { dayOf, limitWords, modeName, modeOf, problem, whyNoAi } from "./lib/words.js";
import { decideScreen } from "./screens/decide.js";
import { questionScreen, reportScreen } from "./screens/report.js";
import { resultScreen } from "./screens/result.js";
import { startScreen } from "./screens/start.js";
import { runsScreen } from "./screens/runs.js";
import { watchScreen } from "./screens/watch.js";

const $ = (id) => document.getElementById(id);
const FLOOD = "Flooded hall"; // the example behind the main button
const STEP = { report: "Report", question: "Report", watch: "Watch", decide: "Decide", result: "Result" };

const state = {
  world: null, // the official timetable and fixed facts
  run: null, // the run on screen
  picked: 0, // the option being looked at
  draft: { report: "", now: "" }, // what has been typed, kept when going back
  objection: "", // the same, for an objection to the options
};
let screen = ""; // the one showing
let shown = ""; // what it was drawn from, so polling doesn't rebuild it
let watching = null;
let sent = false; // an approval or rejection is on its way
let polling = 0;

const remember = (id) => { try { id ? localStorage.setItem("run", id) : localStorage.removeItem("run"); } catch { /* private mode */ } };
const recall = () => { try { return localStorage.getItem("run"); } catch { return null; } };

// --- which screen ---

const deciding = () => ["plan", "tradeoff"].includes(state.run?.waiting?.type);

/** Where the run itself has got to. */
function natural() {
  const { run } = state;
  if (!run) return "start";
  if (run.status || sent || ["apply", "notify"].includes(run.next)) return "result";
  if (run.waiting?.type === "question") return "question";
  return deciding() ? "decide" : "watch";
}

/** Where someone may go without losing anything. */
function allowed(name) {
  const at = natural();
  return name === at || ["start", "report", "runs"].includes(name) || (name === "watch" && ["watch", "decide"].includes(at));
}

function go(name, { push = true } = {}) {
  if (!allowed(name)) name = natural();
  if (name !== screen) {
    if (push && screen) history.pushState({ screen: name }, "");
    else history.replaceState({ screen: name }, "");
    screen = name;
    $("toast").hidden = true; // a message about the last screen must not cover this one
    shown = "";
    scrollTo(0, 0);
  }
  draw();
}
addEventListener("popstate", (e) => go(e.state?.screen || "start", { push: false }));

/** The run moved on. Someone reading the report or the start screen is left where they are. */
function follow() {
  const at = natural();
  if (["start", "report", "runs"].includes(screen)) return draw();
  // The options wait until the exams have been seen moving. After an objection that led nowhere, nothing moves.
  if (screen === "watch" && at === "decide" && !state.run.waiting.error) return draw();
  go(at);
}

// --- drawing ---

function draw() {
  const { world, run } = state;
  $("mode").textContent = modeName(world, run);
  $("mode").dataset.mode = modeOf(world, run);
  document.body.dataset.screen = screen;
  drawProgress($("progress"), STEP[screen]);
  drawDetails(state);
  if (screen === "watch") {
    if (!shown) { watching = watchScreen(); show(watching.view); shown = "watch"; }
    watching.update(state, { decide: async () => go("decide"), back: async () => go("report"), resume });
    return;
  }
  const key = JSON.stringify([screen, screen === "start" ? floodFixed() : null, world.ai, world.ai_down, run && [run.id, run.status, run.waiting, run.running, run.next, run.error, run.notices]]);
  if (screen === "runs") {
    if (shown === "runs") return;
    shown = "runs";
    show(runsScreen({ world, data: state.runs, open: state.reading, back: async () => go(state.run && !state.run.status ? natural() : "start") }));
    return;
  }
  if (screen === "report" ? shown : key === shown) return; // never redraw what someone is typing
  shown = key;
  show({ start: drawStart, report: drawReport, question: drawQuestion, decide: drawDecide, result: drawResult }[screen]());
}

function show(view) {
  $("screen").replaceChildren(view);
  $("screen").focus({ preventScroll: true });
}

const drawStart = () => startScreen({
  world: state.world, hero: state.hero, runs: state.runs, floods: state.floods, tested: state.tested, posted: state.posted,
  note: whyNoAi(state.world, null), fixed: floodFixed(), onWatch: () => onSampleWeek(() => flood([])), onReal: () => onReal(() => flood([])), onReport: async () => go("report"), onOwn: async () => { go("report"); document.querySelector(".own").scrollIntoView({ block: "center" }); },
  onExample: (title) => onSampleWeek(async () => {
    const { report, now } = state.world.examples.find((e) => e.title === title);
    Object.assign(state.draft, { report, now });
    shown = "";
    go("report");
  }),
  onSeals: async () => { $("history-box").open = true; $("details").showModal(); $("history-box").scrollIntoView(); $("check-seals").click(); },
  onMisread: () => onSampleWeek(() => flood(["wrong_day"])),
  onBreak: async () => { $("faults-box").open = true; $("details").showModal(); $("faults-box").scrollIntoView(); },
  onRuns: () => openRuns(), onRun: openRuns,
});

/** The committed live Gemini results, loaded once. */
async function openRuns(id = "") {
  state.runs ??= await api("/web/data/live-runs.json");
  state.reading = id;
  go("runs");
}

const drawReport = () => reportScreen({
  world: state.world, draft: state.draft, note: whyNoAi(state.world, null), onSend: () => begin([]),
  onLoad: async (csv) => { const { exams, bent } = await api("/api/timetable", { csv }); await changed(`Loaded. ${exams} exams, no clashes.${bent.length ? ` It already breaks a flexible rule, so repairs may too: ${bent.map((id) => state.world.rules[id] || id).join(", ")}.` : ""}`); },
  onSample: async () => { await api("/api/timetable/sample", {}); await changed("Back to the sample timetable."); },
  onReal: () => onReal(async () => go("report")),
  back: state.run && !state.run.status ? ["Return to your repair", async () => go(state.run.waiting?.type === "question" ? "question" : "watch")] : ["Back", async () => go("start")],
});

const drawQuestion = () => questionScreen({
  question: state.run.waiting.question, error: state.run.waiting.error, note: whyNoAi(state.world, state.run), back: ["Back", async () => go("report")],
  onSend: async (text) => { if (!text) throw new Error("Type an answer first."); await answer(text); go("watch"); await poll(); },
});

function drawDecide() {
  const { world, run } = state, w = run.waiting;
  const suggested = suggestion(w);
  const plan = w.type === "plan" ? planOptions(w.options, suggested, world) : null;
  /** What each option would do to the week, as a picture. */
  const mapped = (cards, choices) => cards.map((card, n) => ({ ...card, map: choices[n].timetable && repairMap(world, w.situation.closed_halls, choices[n].timetable, `The week with ${choices[n].changes.length} exams moved`) }));
  const settle = (value) => async () => { await answer(value()); sent = true; go("result"); await poll(); };
  const back = link("Back", async () => go("watch"));
  // The AI was unreachable for a moment, so offer the same report again. A run that lost its AI doesn't count towards the limit.
  const again = run.ai?.why === "outage" && link(`Try ${world.provider || "the AI"} again`, () => begin([]));
  const shared = {
    notes: [w.error, whyNoAi(world, run)], picked: state.picked,
    onPick: (n) => { state.picked = n; drawDetails(state); },
  };
  if (plan) return decideScreen({
    ...shared, question: plan.question, lead: `${problem(world, w.situation)}. ${plan.shared}`, options: mapped(plan.cards, w.options),
    approve: mainButton("Approve", settle(() => ({ approve: true, option: state.picked + 1 }))),
    links: [link("Reject all", settle(() => ({ approve: false }))), back, again].filter(Boolean),
    objection: {
      example: `For example: ${exampleObjection(w.options[Math.max(0, suggested)])}`, limits: (w.limits || []).map((x) => limitWords(world, x)),
      draft: state.objection, onDraft: (text) => { state.objection = text; },
      onObject: async (text) => {
        if (!text) throw new Error("Say what is wrong first.");
        await answer({ object: text });
        state.objection = "";
        go("watch");
        await poll();
      },
    },
  });
  return decideScreen({
    ...shared, question: "Which rule can bend?", lead: `${problem(world, w.situation)}. No timetable fits every rule.`, options: mapped(ruleOptions(w.choices, suggested, world), w.choices),
    approve: mainButton("Bend this rule", async () => { await answer({ approve: true, relax: w.choices[state.picked].relax }); go("watch"); await poll(); }),
    // Saying no to a rule that an objection put in question brings the earlier options back.
    links: [link("Keep every rule", w.limits?.length ? async () => { await answer({ approve: false }); go("watch"); await poll(); } : settle(() => ({ approve: false }))), back, again].filter(Boolean),
  });
}

/** Something an officer might really say about this option: the smallest exam it moves can't go there. */
function exampleObjection(option) {
  const c = option.changes.toSorted((a, b) => a.students - b.students || b.exam.localeCompare(a.exam))[0];
  if (!c) return "no exam may move to Friday";
  return c.new_time !== c.old_time ? `${c.title} can't move to ${dayOf(state.world, c.new_time)}` : `${c.title} can't be in ${c.new_hall}`;
}

const drawResult = () => resultScreen({ world: state.world, run: state.run, note: whyNoAi(state.world, state.run), onAgain: async () => forget(), onUndo: undo, onResume: resume });

/** Which option the AI recommends, or -1. */
function suggestion(w) {
  if (w.type === "plan") return w.recommended_option - 1;
  const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
  return w.relax ? w.choices.findIndex((c) => same(c.relax, w.relax)) : -1;
}

// --- doing things ---

const refresh = async () => { state.world = await api("/api/state"); };
const floodFixed = () => {
  const [hall, day] = state.world.examples.find((e) => e.title === FLOOD).closes;
  return state.world.situation.closed_halls.some(([h, slot]) => h === hall && slot.startsWith(day));
};

/** A different timetable: runs and drafts about the last one no longer apply. */
async function switched() {
  polling++;
  await refresh();
  Object.assign(state, { run: null, picked: 0, draft: { report: "", now: state.world.slots[0].id } });
  remember(null);
  shown = "";
}
async function changed(text) {
  await switched();
  go("report");
  toast(text);
}

/** Do something on the real exam session, loading it first if needed. */
async function onReal(then) {
  if (!state.world.real) { await api("/api/timetable/real", {}); await switched(); }
  await then();
}

/** The home page's demos are about the sample week, so leave the real session for them. Someone's own timetable stays. */
async function onSampleWeek(then) {
  if (state.world.real) { await api("/api/timetable/sample", {}); await switched(); }
  await then();
}

async function begin(faults) {
  const { id } = await api("/api/runs", { ...state.draft, faults });
  remember(id);
  sent = false;
  state.run = { id, running: true, next: "intake", events: [], ahead: 0 };
  $("trace").dataset.key = "";
  $("details").close();
  go("watch");
  await poll();
}

/** The real workflow on the flood example. It stops for approval, like any other run. */
async function flood(faults) {
  while (floodFixed() && state.world.can_undo) {
    await api("/api/undo", { expected: state.world.version });
    await refresh();
  }
  const { report, now } = state.world.examples.find((e) => e.title === FLOOD);
  Object.assign(state.draft, { report, now });
  await begin(faults);
}

async function answer(value) {
  await api(`/api/runs/${state.run.id}/answer`, { reply: value, faults: [] });
  state.run = { ...state.run, waiting: null, running: true, next: "" };
}

async function resume() {
  await api(`/api/runs/${state.run.id}/resume`, {});
  await poll();
}

async function undo() {
  const { version } = await api("/api/undo", { expected: state.world.version });
  await refresh();
  $("details").close();
  if (!state.run?.waiting) forget(); else { shown = ""; draw(); }
  toast(`Undone. The earlier timetable is back, saved as version ${version}.`);
}

/** Leave the run and go back to the start. What was typed stays. */
function forget() {
  polling++;
  state.run = null; sent = false;
  remember(null);
  go("start");
}

async function poll() {
  const mine = ++polling;
  let misses = 0;
  while (mine === polling && state.run) {
    try {
      const next = await api(`/api/runs/${state.run.id}`);
      if (!next.running) await refresh();
      if (mine !== polling) return;
      const asked = next.waiting && JSON.stringify(next.waiting) !== JSON.stringify(state.run.waiting);
      state.run = next;
      if (asked) { sent = false; if (deciding()) state.picked = Math.max(0, suggestion(next.waiting)); }
      misses = 0;
    } catch (error) {
      if (mine !== polling) return;
      if (error.status === 404) { forget(); return; }
      if (++misses === 3) toast(error.message);
      await new Promise((done) => setTimeout(done, 1500));
      continue;
    }
    follow();
    if (!state.run?.running) return;
    await new Promise((done) => setTimeout(done, 500));
  }
}

// --- starting up ---

$("open-details").addEventListener("click", () => $("details").showModal());
$("details").addEventListener("click", (e) => { if (e.target === $("details")) $("details").close(); }); // the backdrop
$("undo").addEventListener("click", () => act($("undo"), undo));
$("breakit").addEventListener("click", () => act($("breakit"), async () => {
  const faults = takeFaults();
  if (!faults.length) throw new Error("Pick at least one failure first.");
  await flood(faults);
}));

$("home").addEventListener("click", () => go("start"));

/** The home page's sections, from the header. */
document.querySelectorAll("#site-nav [data-to]").forEach((b) => b.addEventListener("click", () => {
  if (screen !== "start") go("start");
  requestAnimationFrame(() => document.getElementById(b.dataset.to)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));
}));

(async () => {
  // The home page plays solved floods, replays a recorded run and shows the evaluation. Without them it still works.
  const optional = (path) => api(path).catch(() => null);
  try { [, state.hero, state.runs, state.floods, state.tested, state.posted] = await Promise.all([refresh(), ...["hero-run", "live-runs", "floods", "real", "notices"].map((name) => optional(`/web/data/${name}.json`))]); }
  catch (error) { toast(error.message); return; }
  state.draft.now = state.world.slots[0].id;
  // A link passed on by an AI agent (mcp.py) names the run to open.
  const linked = new URLSearchParams(location.search).get("run");
  const id = /^[0-9a-f]{12}$/.test(linked) ? linked : recall();
  if (linked) { remember(id); history.replaceState(null, "", "/"); }
  if (id) {
    try { state.run = await api(`/api/runs/${id}`); } catch { remember(null); }
  }
  if (state.run) {
    Object.assign(state.draft, { report: state.run.report || "", now: state.world.slots[state.run.now ?? 0].id });
    if (deciding()) state.picked = Math.max(0, suggestion(state.run.waiting));
  }
  go(natural(), { push: false });
  if (state.run?.running) await poll();
})();
