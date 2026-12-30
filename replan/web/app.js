import { h, plural } from "./lib/dom.js";
import { planOptions, ruleOptions } from "./lib/options.js";
import { drawProgress } from "./lib/progress.js";
import { decideScreen } from "./screens/decide.js";

const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let reply;
  try { reply = await fetch(path, options); } catch { throw new Error("Can't reach the server. Is it still running?"); }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Try again.");
    error.status = reply.status;
    throw error;
  }
  return data;
}

let world;        // the official timetable and fixed facts
let run = null;   // the run on screen
let preview = null; // the option being looked at
let shown = "";   // which step is on screen, so polling doesn't rebuild it
let polling = 0;

const rule = (id) => world.rules[id] || id;

/** Why keyword rules are standing in for the AI. */
const WHY = {
  visitor: () => `You have used today's live AI allowance (${world.ai.of} a day). It comes back at midnight UTC.`,
  address: () => "Your network has used today's live AI runs. They come back at midnight UTC.",
  budget: () => "This site has used today's AI budget. Live AI comes back at midnight UTC.",
  outage: () => "Gemini could not be reached.",
};

const WORKING = {
  intake: "Reading the report", assess: "Seeing who is affected", solve: "Finding new places",
  negotiate: "Testing which rule could bend", compare: "Comparing the options",
  apply: "Saving the new timetable", notify: "Drafting student notices",
};

// --- the opening ---

const FLOOD = "Flooded hall"; // the example that the main button runs
const floodFixed = () => world.situation.closed_halls.some(([hall, slot]) => hall === "GREAT" && slot.startsWith("Wed"));

const STEPS = ["intake", "assess", "solve", "compare"];

/** Start a run from any button. */
async function begin(report, now, faults) {
  const { id } = await api("/api/runs", { report, now, faults });
  remember(id);
  run = { id, running: true, next: "intake", events: [] };
  $("trace").replaceChildren();
  $("trace").dataset.key = "";
  $("explain").replaceChildren();
  closeAll();
  drawMode(); drawStep(); drawGrid();
  await poll();
}

/** The real workflow on the flood example. It stops at the approval, like any other run. */
async function flood(faults) {
  const example = world.examples.find((e) => e.title === FLOOD);
  while (floodFixed() && world.can_undo) {
    await api("/api/undo", { expected: world.version });
    await refresh();
  }
  $("report").value = example.report;
  $("now").value = example.now;
  drawGrid(); drawVersions();
  await begin(example.report, example.now, faults);
}

// --- timetable ---

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** Slide each moving exam from its old place to its new one. */
function animateMoves() {
  const box = document.querySelector(".scroll");
  const pairs = [...box.querySelectorAll(".exam.to")].map((to) => [box.querySelector(`.exam.from[data-exam="${to.dataset.exam}"]`), to]);
  if (!pairs.length || calm.matches) return;
  pairs.forEach(([from, to], n) => {
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
    to.style.zIndex = 1;
    to.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: "none" }],
      { duration: 900, delay: 400 + n * 200, easing: "cubic-bezier(.3, 0, .2, 1)", fill: "backwards" });
  });
}

/** Narrow screens show a day or two at a time. Dots say which days hold a disruption or a repair. */
function drawDays(days) {
  const cells = [...document.querySelectorAll("#grid tbody tr:first-child td.day")];
  const rows = [...document.querySelectorAll("#grid tbody tr")];
  const has = (n, what) => rows.some((r) => [...r.querySelectorAll("td")].some((td, i) => world.slots[i].date === days[n] && td.matches(what)));
  const go = (n, behavior) => {
    const box = document.querySelector(".scroll");
    box.scrollTo({ left: cells[n].offsetLeft - box.querySelector("tbody th").offsetWidth, behavior });
  };
  let first = -1;
  $("days").replaceChildren(...days.map((d, n) => {
    const bad = has(n, ".closed, :has(.from)"), good = has(n, ":has(.to)");
    if (first < 0 && bad) first = n;
    const el = h("button", { type: "button" }, new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short" }),
      h("span", {}, bad && h("i", { className: "k-closed", title: "Disrupted" }), good && h("i", { className: "k-to", title: "Repaired" })));
    el.addEventListener("click", () => go(n, calm.matches ? "auto" : "smooth"));
    return el;
  }));
  if (first >= 0) go(first, "auto");
}

function drawGrid() {
  // Redrawing would cut the animation short, so only do it when something changed.
  const key = JSON.stringify([world.version, run?.waiting?.situation, preview, run?.status, $("now").value]);
  if ($("grid").dataset.key === key) return;
  $("grid").dataset.key = key;
  const waiting = run?.waiting;
  const pending = waiting?.situation;
  const closed = new Set((pending || world.situation).closed_halls.map(([hall, slot]) => `${hall}|${slot}`));
  const now = world.slots.find((s) => s.id === $("now").value)?.index ?? 0;
  // After approval, the exams that students are being told about are the ones that moved.
  const done = new Set(run?.status === "applied" ? (run.notices || []).map((n) => n.exam) : []);
  const cells = {};
  const put = (booking, exam, kind) => (cells[`${booking.hall}|${booking.slot}`] ??= []).push([exam, kind]);
  for (const [exam, before] of Object.entries(world.timetable)) {
    const after = preview?.[exam];
    if (after && (after.slot !== before.slot || after.hall !== before.hall)) {
      put(before, exam, "from");
      put(after, exam, "to");
    } else put(before, exam, done.has(exam) ? "to" : "");
  }
  const days = [...new Set(world.slots.map((s) => s.date))];
  const first = (s, n) => n === 0 || world.slots[n - 1].date !== s.date;
  const words = { from: "moves from here", to: "new place", "": "" };
  $("grid").replaceChildren(
    h("thead", {},
      h("tr", {}, h("th", { rowSpan: 2, scope: "col" }, "Hall"), days.map((d) => {
        const date = new Date(`${d}T12:00:00`);
        return h("th", { className: "day", colSpan: world.slots.filter((s) => s.date === d).length, scope: "colgroup" },
          date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }));
      })),
      h("tr", {}, world.slots.map((s, n) => h("th", { scope: "col", className: first(s, n) ? "day" : "" }, s.start)))),
    h("tbody", {}, world.halls.map((hall) => h("tr", {},
      h("th", { scope: "row" }, hall.name, h("small", {}, `${hall.capacity} seats`)),
      world.slots.map((s, n) => {
        const key = `${hall.id}|${s.id}`;
        const isClosed = closed.has(key);
        return h("td", {
          className: [first(s, n) && "day", s.index < now && "past", isClosed && "closed"].filter(Boolean).join(" "),
          title: isClosed ? `${hall.name} is closed` : "",
        }, h("div", { className: "cell" }, isClosed && !cells[key] ? h("span", { className: "shut" }, "Closed") : null, (cells[key] || []).map(([exam, kind]) => {
          const el = h("span", { className: `exam ${kind}`, title: [world.exams[exam].title, words[kind]].filter(Boolean).join(", ") },
            exam, h("small", {}, String(world.exams[exam].students)));
          el.dataset.exam = exam;
          return el;
        })));
      })))),
  );
  $("key-bad").hidden = !document.querySelector("#grid .closed, #grid .from");
  $("key-good").hidden = !document.querySelector("#grid .to");
  drawDays(days);
  if (preview) animateMoves();
}

function drawVersions() {
  $("version").textContent = `Version ${world.version}`;
  $("versions").replaceChildren(...world.history.map((v) => h("li", {}, h("b", {}, `${v.version}. `), v.label)));
  $("undo").disabled = !world.can_undo || Boolean(run?.running);
}

// --- trace ---

/** Google's error text is long and technical, so say what it means. */
function reason(why) {
  if (/^error 429/.test(why)) return "quota used up for now";
  if (/^error 5/.test(why)) return "Google says it is overloaded";
  if (/timeout/i.test(why)) return "timed out";
  return why.split(": ")[0];
}

/** Name slots the way people do: "Wed 09:00, 12:30, 16:00". */
function when(ids) {
  const days = new Map();
  for (const id of ids) {
    const s = world.slots.find((x) => x.id === id);
    if (s) days.set(s.day, [...(days.get(s.day) || []), s.start]);
  }
  return [...days].map(([day, starts]) => `${day} ${starts.join(", ")}`).join("; ");
}

const quoted = (text) => h("q", {}, text);
const line = (...parts) => h("p", {}, ...parts);

/** What an agent concluded, laid out from its own validated answer. The words are the agent's. */
function conclusion(e) {
  const a = e.answer;
  if (e.agent === "intake") {
    if (a.question) return [line(h("strong", {}, "Too unclear to act on, so it asked: "), quoted(a.question))];
    return [...a.closures.map((c) => [world.halls.find((x) => x.id === c.hall)?.name || c.hall, "closed", c]),
      ...a.absences.map((x) => [world.invigilators[x.invigilator] || x.invigilator, "away", x])]
      .map(([name, state, item]) => line(h("strong", {}, `${name} ${state}: `), `${when(item.slots)}. Evidence: `, quoted(item.quote)));
  }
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
    case "fallback": return [`${/^No usable answer/.test(e.why) ? "Two unusable answers" : "No model available"}, so plain code took over this step`, true];
    case "resumed": return [`Picked up from saved progress after the run stopped. Next step: ${(WORKING[e.next] || "the last one").toLowerCase()}.`];
    case "switched": return ["Gemini could not be reached, so the run carried on in practice mode"];
    case "affected": return [`${plural(e.exams, "exam")} and ${plural(e.students, "student")} affected`];
    case "solved": return [`Found ${plural(e.plans, "valid repair")}`];
    case "conflict": return [e.possible ? `No valid timetable. In the way: ${e.rules.map(rule).join("; ")}` : "No valid timetable, even with every flexible rule relaxed", true];
    case "passed": return [`Independently confirmed ${plural(e.plans, "repair")}`];
    case "started": return ["Report received"];
    case "saved": return [`Saved as version ${e.version}`];
    case "tool": {
      const rules = (e.input?.rules || []).map(rule).join("; ");
      const out = e.output || {};
      return [`Tested relaxing "${rules}": ${out.possible ? `works, ${plural(out.students_with_new_time, "student")} get a new time` : "no valid timetable"}`];
    }
    default: return [e.event];
  }
}

function drawTrace() {
  const list = $("trace");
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

// --- live or practice ---

/** Say plainly whether AI is involved: for the run on screen, or for the next one if there is none. */
function drawMode() {
  const live = (run?.ai || world.ai).mode === "live";
  $("mode").textContent = !live ? "Practice mode, no AI" : run?.ai ? "Live AI" : `Live AI, ${plural(world.ai.left, "run")} left today`;
  $("mode").hidden = false;
  const why = world.ai.mode !== "live" && WHY[world.ai.why];
  $("limit").textContent = why ? `${why()} New runs use practice mode: simple keyword rules, no AI.` : "";
  $("limit").hidden = !why;

  const ai = run?.ai;
  $("runmode").hidden = !ai;
  if (!ai) return;
  const cost = run.dollars ? ` Cost so far: $${run.dollars.toFixed(4)}.` : "";
  $("runmode").textContent = ai.mode === "live" ? `Live run: Gemini is answering.${cost}`
    : `${switched() ? "This run switched to practice mode" : "Practice run"}: keyword rules, no AI.${cost}`;
}

const switched = () => run?.ai?.mode === "practice" && run.events.some((e) => e.event === "switched");

/** Why there is no AI, when live AI was expected. Never left out of the main screen. */
function whyNoAi() {
  const ai = run?.ai || world.ai;
  const why = ai.mode !== "live" && WHY[ai.why];
  return why ? h("p", { className: "note" }, `${why()} ${run ? "This run uses" : "Runs use"} simple rules instead, with no AI.`) : null;
}

// --- the main screen: one message, one main button ---

const short = (time) => time.replace(/^(\w{3})\w* .* at /, "$1 ");
const gets = (n) => `${plural(n, "student")} ${n === 1 ? "gets" : "get"}`;

const cost = (o) => [
  o.students_with_new_time ? `${gets(o.students_with_new_time)} a new time, ${o.students_with_an_exam_moved_earlier ? `${o.students_with_an_exam_moved_earlier} of them earlier` : "none earlier"}.` : "No student gets a new time.",
  o.students_with_only_a_new_hall && `${gets(o.students_with_only_a_new_hall)} only a new hall.`,
  !o.proven_least_disruptive && "A gentler fix may exist.",
].filter(Boolean).join(" ");

const moves = (changes) => h("ul", { className: "moves" }, changes.map((c) => h("li", {}, h("strong", {}, c.exam), " ",
  [c.new_time !== c.old_time && c.new_time, c.new_hall !== c.old_hall && c.new_hall].filter(Boolean).join(", "))));

/** What is newly wrong, in a few words: "Great Hall closed". */
function problem(situation) {
  const known = (list, [a, b]) => list.some(([x, y]) => x === a && y === b);
  const fresh = (name) => [...new Set(situation[name].filter((x) => !known(world.situation[name], x)).map(([id]) => id))];
  const halls = fresh("closed_halls").map((id) => world.halls.find((x) => x.id === id).name);
  const staff = fresh("away").map((id) => world.invigilators[id]);
  return [halls.length > 2 ? `${halls.length} halls closed` : halls.length && `${halls.join(" and ")} closed`,
    staff.length > 2 ? `${staff.length} staff away` : staff.length && `${staff.join(" and ")} away`].filter(Boolean).join(", ") || "Something changed";
}

/** Say how each option differs from the others. Worked out by code from the options themselves. */
function differences(options) {
  const place = (o, exam) => { const c = o.changes.find((x) => x.exam === exam); return c && `${c.new_time}|${c.new_hall}`; };
  const all = [...new Set(options.flatMap((o) => o.changes.map((c) => c.exam)))]
    .sort((a, b) => world.exams[b].students - world.exams[a].students);
  // The biggest exam that doesn't go to the same place in every option.
  const key = all.find((exam) => new Set(options.map((o) => place(o, exam))).size > 1);
  const names = (o) => o.changes.map((c) => c.exam);
  const spots = options.map((o) => o.changes.find((c) => c.exam === key)).filter(Boolean);
  const varies = (field) => new Set(spots.map((c) => c[field])).size > 1;
  return options.map((o, n) => {
    const move = o.changes.find((c) => c.exam === key);
    const title = move ? `${key} to ${[varies("new_time") || !varies("new_hall") ? short(move.new_time) : "", varies("new_hall") ? move.new_hall : ""].filter(Boolean).join(", ")}` : key ? `${key} stays` : "";
    if (!n || options.length < 2) return { title, compared: "" };
    const more = names(o).filter((e) => !names(options[0]).includes(e));
    const fewer = names(options[0]).filter((e) => !names(o).includes(e));
    const gap = (field, text) => { const d = o[field] - options[0][field]; return d && `${plural(Math.abs(d), d > 0 ? "more student" : "fewer student")} ${text}`; };
    const parts = [
      more.length && fewer.length ? `moves ${more.join(", ")} instead of ${fewer.join(", ")}` : more.length ? `also moves ${more.join(", ")}` : fewer.length && `leaves ${fewer.join(", ")} alone`,
      gap("students_with_new_time", "with a new time"), gap("students_with_an_exam_moved_earlier", "moved earlier"),
      gap("students_with_only_a_new_hall", "with only a new hall"),
    ].filter(Boolean);
    return { title, compared: `Compared with option 1: ${parts.join("; ") || "the same cost, only a different place"}.` };
  });
}

/** A row of choices. The picked one is what the main button acts on. */
function choices(items, picked, onPick) {
  return h("div", { className: "choices", role: "radiogroup" }, items.map((item, n) => {
    const input = h("input", { type: "radio", name: "choice", value: String(n), checked: n === picked });
    input.addEventListener("change", () => onPick(n));
    return h("label", {}, input, h("strong", {}, item.title), h("span", {}, item.tag));
  }));
}

function button(text, action, className = "link") {
  const el = h("button", { type: "button", className }, text);
  el.addEventListener("click", () => act(el, action));
  return el;
}
const main = (text, action) => button(text, action, "main");
const actions = (...items) => h("div", { className: "actions" }, items);
const details = (text = "How it decided") => button(text, async () => $("details").showModal());
const closeAll = () => { document.querySelectorAll("dialog[open]").forEach((d) => d.close()); $("more").open = false; };

/** Run an action once, showing any problem instead of failing silently. */
async function act(el, action) {
  el.disabled = true;
  try { await action(); } catch (error) { toast(error.message); } finally { if (el.isConnected) el.disabled = false; }
}

const reply = (value) => async () => {
  await api(`/api/runs/${run.id}/answer`, { reply: value(), faults: takeFaults() });
  await poll();
};

const head = (title, ...rest) => [h("h2", {}, title), ...rest];
const sub = (text) => h("p", { className: "sub" }, text);

function drawOpening() {
  const el = main(floodFixed() ? "Undo the fix and watch again" : "Watch it fix a flood", () => flood([]));
  el.id = "demo";
  return head("An exam hall floods. Replan repairs the timetable.", sub("Clash-free options in seconds. Nothing changes until you approve."), whyNoAi(), actions(el));
}

function drawBusy() {
  const next = run.next === "negotiate" ? "solve" : run.next;
  const at = STEPS.includes(next) ? STEPS.indexOf(next) : STEPS.length;
  const hit = run.events.findLast((e) => e.event === "affected");
  const text = hit ? `${plural(hit.exams, "exam")} and ${plural(hit.students, "student")} affected.` : run.report ? `\u201c${run.report}\u201d` : "";
  return head(WORKING[run.next] || "Working", sub(text), whyNoAi(),
    h("div", { className: "bar" }, STEPS.map((_, n) => h("i", { className: n < at ? "done" : n === at ? "now" : "" }))),
    actions(details("Watch each step")));
}

function drawQuestion(w) {
  const box = h("input", { type: "text", maxLength: 500, id: "reply", autocomplete: "off", placeholder: "Type your answer" });
  box.setAttribute("aria-label", w.question);
  const send = main("Send answer", async () => {
    if (!box.value.trim()) throw new Error("Type an answer first.");
    await reply(() => box.value.trim())();
  });
  box.addEventListener("keydown", (e) => { if (e.key === "Enter") send.click(); });
  return head(w.question, sub("The report isn't clear enough to act on."), whyNoAi(), actions(box, send, details()));
}

/** Going back keeps the report and leaves these options waiting: closing the report returns to them. */
const decideLinks = (none) => [button(none, reply(() => ({ approve: false }))), button("Back", async () => $("report-box").showModal())];

function drawTradeoff(w) {
  const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
  const suggested = w.relax ? w.choices.findIndex((c) => same(c.relax, w.relax)) : -1;
  let pick = Math.max(0, suggested);
  const look = (n) => {
    pick = n;
    const c = w.choices[n];
    explain(h("h3", {}, "What would change"), moves(c.changes), h("h3", {}, "Why"), h("p", {}, w.reason), w.downside && h("p", {}, `Downside: ${w.downside}`));
  };
  look(pick);
  return [decideScreen({
    question: "Which rule can bend?", lead: `${problem(w.situation)}. No timetable fits every rule.`, note: whyNoAi(),
    options: ruleOptions(w.choices, world.exams, rule), picked: pick, suggested, onPick: look,
    approve: main("Bend this rule", reply(() => ({ approve: true, relax: w.choices[pick].relax }))),
    links: decideLinks("Keep every rule"),
  })];
}

function drawPlan(w) {
  const suggested = w.recommended_option - 1;
  let pick = suggested;
  const differ = differences(w.options);
  const { question, shared, cards } = planOptions(w.options, world.exams);
  const away = [...new Set(w.situation.away.map(([who]) => world.invigilators[who]))];
  const look = (n) => {
    pick = n;
    const o = w.options[n];
    preview = o.timetable;
    explain(h("h3", {}, `What option ${n + 1} changes`), o.changes.length ? moves(o.changes) : h("p", {}, "Only invigilators change."),
      o.exams_with_only_staff_changes ? h("p", {}, `${plural(o.exams_with_only_staff_changes, "exam")} only change staff.`) : null,
      differ[n].compared && h("p", {}, differ[n].compared),
      !o.proven_least_disruptive && h("p", {}, "The solver ran out of time on this one. It breaks no rules, but a less disruptive version may exist."),
      h("h3", {}, "Why"), h("p", {}, w.impact.summary), h("p", {}, w.summary, " ", w.reason),
      away.length ? h("p", {}, `Away: ${away.join(", ")}`) : null,
      w.relaxed.length ? h("p", {}, `Rule bent with approval: ${w.relaxed.map(rule).join("; ")}`) : null);
  };
  look(pick);
  return [decideScreen({
    question, lead: `${problem(w.situation)}. ${shared}`, note: whyNoAi(),
    options: cards, picked: pick, suggested, onPick: look,
    approve: main("Approve", reply(() => ({ approve: true, option: pick + 1 }))),
    links: [...decideLinks("Reject all"), button("See the timetable", async () => showTimetable(), "link last")],
  })];
}

/** The picked option on the full timetable, behind a click. */
function showTimetable() {
  $("timetable-box").append(document.querySelector(".board"));
  $("timetable-box").showModal();
  $("grid").dataset.key = ""; // draw again, so the exams are seen moving
  drawGrid();
}

function drawEnd() {
  const notices = run.notices || [];
  $("details-title").textContent = notices.length ? "Student notices" : "How it decided";
  const again = main("Start again", async () => { forget(); });
  explain();
  if (run.status !== "applied") {
    return head({ rejected: "Nothing was changed", no_change: "No change needed" }[run.status] || "No repair was made", sub(run.message), whyNoAi(), actions(again, details()));
  }
  if (notices.length) explain(h("p", { className: "soft" }, "Drafts only. None sent."), notices.map((n) => h("p", {}, h("strong", {}, `${n.exam} `), n.message)));
  return head("Timetable repaired", sub(notices.length ? `${plural(notices.length, "student notice")} drafted. None sent.` : run.message), whyNoAi(),
    actions(notices.length ? main("Read the notices", async () => $("details").showModal()) : again,
      button("Undo", async () => $("undo").click()), notices.length ? null : details()));
}

function drawInterrupted() {
  explain(run.error && h("p", {}, run.error));
  return head("Stopped part-way. Nothing is lost.", sub(`Next: ${(WORKING[run.next] || "the last step").toLowerCase()}.`), whyNoAi(),
    actions(main("Continue", async () => {
      await api(`/api/runs/${run.id}/resume`, {});
      await poll();
    }), details()));
}

/** Detail that stays behind a click. */
function explain(...parts) {
  $("explain").replaceChildren(...parts.flat().filter(Boolean));
}

function drawStep() {
  const step = $("step");
  const busy = Boolean(run?.running);
  $("go").disabled = $("breakit").disabled = busy;
  const key = JSON.stringify(!run ? ["open", floodFixed(), world.ai] : busy ? ["busy", run.next, run.report, run.events.some((e) => e.event === "affected"), run.ai]
    : [run.id, run.waiting, run.status, run.error, run.events.length]);
  if (key === shown) return;
  shown = key;
  preview = null;
  $("details-title").textContent = "How it decided";
  if (busy && step.contains(document.activeElement)) step.focus({ preventScroll: true });
  const draw = !run ? drawOpening : busy ? drawBusy : { question: drawQuestion, tradeoff: drawTradeoff, plan: drawPlan }[run.waiting?.type];
  const parts = draw ? draw(run?.waiting) : run.status ? drawEnd() : drawInterrupted();
  if (run?.waiting?.error) parts.splice(2, 0, h("p", { className: "note" }, run.waiting.error));
  step.replaceChildren(...parts.flat().filter(Boolean));
  const deciding = !busy && ["plan", "tradeoff"].includes(run?.waiting?.type);
  document.body.classList.toggle("on-decide", deciding);
  if (deciding) drawProgress($("progress"), "Decide");
  if (run && !busy) { step.focus({ preventScroll: true }); scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" }); }
}

/** Leave the run on screen and go back to the opening. */
function forget() {
  run = null; remember(null);
  $("trace").replaceChildren(); $("trace").dataset.key = "";
  explain(); drawMode(); drawStep(); drawGrid();
}

// --- keeping up to date ---

function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 6000);
}

function takeFaults() {
  const boxes = [...document.querySelectorAll(".break input:checked")];
  boxes.forEach((b) => { b.checked = false; });
  return boxes.map((b) => b.value);
}

const remember = (id) => { try { id ? localStorage.setItem("run", id) : localStorage.removeItem("run"); } catch { /* private mode */ } };
const recall = () => { try { return localStorage.getItem("run"); } catch { return null; } };

async function refresh() {
  world = await api("/api/state");
}

async function poll() {
  const mine = ++polling;
  let misses = 0;
  let counted = false;
  while (mine === polling && run) {
    try {
      const next = await api(`/api/runs/${run.id}`);
      if (mine !== polling) return;
      counted = Boolean(next.ai) && !run.ai; // this run has just used one of today's runs
      run = next;
      misses = 0;
    } catch (error) {
      if (mine !== polling) return;
      if (error.status === 404) { forget(); return; }
      if (++misses === 3) toast(error.message);
      await new Promise((done) => setTimeout(done, 1500));
      continue;
    }
    if (!run.running || counted) await refresh();
    if (mine !== polling) return;
    drawMode(); drawStep(); drawTrace(); drawGrid(); drawVersions();
    if (!run.running) return;
    await new Promise((done) => setTimeout(done, 500));
  }
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  act($("go"), () => begin($("report").value, $("now").value, takeFaults()));
});
$("timetable-box").addEventListener("close", () => document.querySelector("main").append(document.querySelector(".board")));
$("open-details").addEventListener("click", () => $("details").showModal());
$("open-report").addEventListener("click", () => { $("more").open = false; $("report-box").showModal(); });
$("open-break").addEventListener("click", () => { $("more").open = false; $("break-box").showModal(); });
document.addEventListener("click", (e) => {
  if (!$("more").contains(e.target)) $("more").open = false;
  if (e.target instanceof HTMLDialogElement) e.target.close(); // a click on the backdrop
});
$("breakit").addEventListener("click", () => act($("breakit"), async () => {
  const faults = takeFaults();
  if (!faults.length) throw new Error("Pick at least one failure first.");
  await flood(faults);
}));

$("undo").addEventListener("click", () => act($("undo"), async () => {
  const { version } = await api("/api/undo", { expected: world.version });
  await refresh();
  if (!run?.waiting) forget(); else drawGrid();
  $("more").open = false;
  toast(`Undone. The earlier timetable is back, saved as version ${version}.`);
}).then(drawVersions));

$("now").addEventListener("change", drawGrid);

(async () => {
  try { await refresh(); } catch (error) { toast(error.message); return; }
  $("place").textContent = world.university;
  drawMode();
  $("now").append(...world.slots.map((s) => h("option", { value: s.id }, `${s.day} ${s.start}`)));
  $("examples").append(...world.examples.map((e) => {
    const el = h("button", { type: "button" }, e.title);
    el.addEventListener("click", () => { $("report").value = e.report; $("now").value = e.now; drawGrid(); });
    return el;
  }));
  drawStep(); drawGrid(); drawVersions();
  const id = recall();
  if (id) { run = { id, running: true, events: [] }; await poll(); if (run?.now !== undefined && run.now !== null) { $("now").value = world.slots[run.now].id; $("report").value = run.report || ""; drawGrid(); } }
})();
