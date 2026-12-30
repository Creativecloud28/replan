"use strict";
const $ = (id) => document.getElementById(id);

/** Build an element. Text is always inserted as text, never as HTML. */
function h(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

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
let picked = 0;   // its place in the list
let shown = "";   // which step is on screen, so polling doesn't rebuild it
let polling = 0;

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const rule = (id) => world.rules[id] || id;

/** Why keyword rules are standing in for the AI. */
const WHY = {
  visitor: () => `You have used today's live AI allowance (${world.ai.of} a day). It comes back at midnight UTC.`,
  address: () => "Your network has used today's live AI runs. They come back at midnight UTC.",
  budget: () => "This site has used today's AI budget. Live AI comes back at midnight UTC.",
  outage: () => "Gemini could not be reached.",
};

const WORKING = {
  intake: "Reading the report", assess: "Working out who is affected", solve: "Searching for valid timetables",
  negotiate: "Testing which rule could bend", compare: "Comparing the options",
  apply: "Saving the new timetable", notify: "Drafting student notices",
};

// --- the opening ---

const FLOOD = "Flooded hall"; // the example that the main button runs
const floodFixed = () => world.situation.closed_halls.some(([hall, slot]) => hall === "GREAT" && slot.startsWith("Wed"));

const STEPS = [["intake", "Read the report"], ["assess", "See who is affected"], ["solve", "Solve and check"], ["compare", "Compare options"], ["", "You decide"]];

function drawHero() {
  const busy = Boolean(run?.running);
  $("demo").disabled = $("breakit").disabled = busy;
  $("demo").textContent = busy ? "Working on it" : floodFixed() && !run?.waiting ? "Undo the fix and watch again" : "Watch it fix a flood";

  $("progress").hidden = !run;
  if (run) {
    const next = run.next === "negotiate" ? "solve" : run.next;
    const at = run.status ? STEPS.length : run.waiting?.type === "question" ? 0 : run.waiting?.type === "tradeoff" || run.waiting?.type === "plan"
      ? 4 : Math.max(0, STEPS.findIndex(([id]) => id === next));
    const saving = ["apply", "notify"].includes(run.next);
    $("progress").replaceChildren(...STEPS.map(([, text], n) => {
      const state = saving || n < at ? "done" : n === at ? (busy ? "now" : "yours") : "";
      const el = h("li", { className: state }, text);
      if (n === at && !saving) el.setAttribute("aria-current", "step");
      return el;
    }));
  }
  drawNumbers();
}

/** Seconds from the report to the options, if nobody was asked anything on the way. */
function thinkingTime() {
  const events = run.events;
  const began = events.find((e) => e.event === "started");
  const ended = events.find((e) => e.agent === "explainer" && ["answer", "fallback"].includes(e.event));
  const paused = events.some((e) => e.event === "resumed" || e.agent === "negotiator" || e.answer?.question);
  return began && ended && !paused ? ended.at - began.at : null;
}

/** Every number comes from the timetable or from this run's own record. */
function drawNumbers() {
  const find = (name) => run?.events.findLast((e) => e.event === name);
  const hit = find("affected");
  let tiles;
  if (!hit) {
    tiles = [[world.students, "students"], [Object.keys(world.exams).length, "exams"], [world.halls.length, "halls"], [world.slots.length, "time slots"]];
  } else {
    const solved = find("passed");
    const seconds = thinkingTime();
    const option = run.waiting?.type === "plan" ? run.waiting.options[picked] : null;
    tiles = [
      [hit.students, "students affected"],
      option ? [option.changes.length, `of ${Object.keys(world.exams).length} exams move`] : [hit.exams, hit.exams === 1 ? "exam affected" : "exams affected"],
      [solved ? solved.plans : "–", "repairs passed every check"],
      option && !seconds ? [option.students_with_an_exam_moved_earlier, "students moved earlier"]
        : [seconds ? `${seconds.toFixed(0)}s` : "–", "from report to options"],
    ];
  }
  $("numbers").replaceChildren(...tiles.map(([n, text]) => h("div", {}, h("dt", {}, text), h("dd", {}, String(n)))));
}

/** Start a run from any button. */
async function begin(report, now, faults) {
  const { id } = await api("/api/runs", { report, now, faults });
  remember(id);
  run = { id, running: true, next: "intake", events: [] };
  $("trace").replaceChildren();
  $("trace").dataset.key = "";
  drawHero();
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
  if (!pairs.length) return;
  // Bring the first move into view beside the fixed hall names.
  const hall = box.querySelector("tbody th").offsetWidth;
  const left = Math.min(...pairs.map(([from]) => from.parentElement.offsetLeft));
  box.scrollLeft = Math.max(0, left - hall - 8);
  if (calm.matches) return;
  pairs.forEach(([from, to], n) => {
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
    to.style.position = "relative";
    to.style.zIndex = 1;
    to.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: "none" }],
      { duration: 1100, delay: 600 + n * 250, easing: "cubic-bezier(.3, 0, .2, 1)", fill: "backwards" });
  });
}

function drawGrid() {
  // Redrawing would cut the animation short, so only do it when something changed.
  const key = JSON.stringify([world.version, run?.waiting?.situation, preview, $("now").value]);
  if ($("grid").dataset.key === key) return;
  $("grid").dataset.key = key;
  const waiting = run?.waiting;
  const pending = waiting?.situation;
  const closed = new Set((pending || world.situation).closed_halls.map(([hall, slot]) => `${hall}|${slot}`));
  const now = world.slots.find((s) => s.id === $("now").value)?.index ?? 0;
  const cells = {};
  const put = (booking, exam, kind) => (cells[`${booking.hall}|${booking.slot}`] ??= []).push([exam, kind]);
  for (const [exam, before] of Object.entries(world.timetable)) {
    const after = preview?.[exam];
    if (after && (after.slot !== before.slot || after.hall !== before.hall)) {
      put(before, exam, "from");
      put(after, exam, "to");
    } else put(before, exam, "");
  }
  const days = [...new Set(world.slots.map((s) => s.date))];
  const first = (s, n) => n === 0 || world.slots[n - 1].date !== s.date;
  const words = { from: "moves from here", to: "moves to here", "": "" };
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
        }, (cells[key] || []).map(([exam, kind]) => {
          const el = h("span", { className: `exam ${kind}`, title: [world.exams[exam].title, words[kind]].filter(Boolean).join(", ") },
            exam, h("small", {}, String(world.exams[exam].students)));
          el.dataset.exam = exam;
          return el;
        }));
      })))),
  );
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

/** Say plainly whether AI is involved: in the header for the next run, and above the run on screen. */
function drawMode() {
  const live = world.ai.mode === "live";
  $("mode").textContent = live ? `Live AI: ${world.ai.left} of ${plural(world.ai.of, "run")} left today` : "Practice mode: keyword rules, no AI";
  $("mode").className = live ? "mode live" : "mode";
  $("mode").hidden = false;
  const why = !live && WHY[world.ai.why];
  $("limit").textContent = why ? `${why()} New runs use practice mode: simple keyword rules, no AI.` : "";
  $("limit").hidden = !why;

  const ai = run?.ai;
  $("runmode").hidden = !ai;
  if (!ai) return;
  $("runmode").className = ai.mode;
  const mixed = ai.mode === "practice" && run.events.some((e) => e.event === "call" && e.dollars);
  const cost = run.dollars ? ` Cost so far: $${run.dollars.toFixed(4)}.` : "";
  $("runmode").textContent = ai.mode === "live" ? `Live run: Gemini is answering.${cost}`
    : `${mixed ? "This run switched to practice mode" : "Practice run"}: keyword rules, no AI. ${ai.why !== world.ai.why && WHY[ai.why]?.() || ""}${cost}`;
}

// --- the decision panel ---

const cost = (o) => [
  `${plural(o.students_with_new_time, "student")} get a new time`,
  o.students_with_an_exam_moved_earlier ? `${o.students_with_an_exam_moved_earlier} of them earlier` : "nobody earlier",
  o.students_with_only_a_new_hall && `${o.students_with_only_a_new_hall} only change hall`,
].filter(Boolean).join(", ");

const unproven = (o) => !o.proven_least_disruptive && h("p", { className: "unproven" },
  "The solver ran out of time on this one. It breaks no rules, but a less disruptive version may exist.");

const moves = (changes) => h("ul", {}, changes.map((c) => h("li", {}, h("strong", {}, c.exam), " ",
  [c.new_time !== c.old_time && c.new_time, c.new_hall !== c.old_hall && c.new_hall].filter(Boolean).join(", "))));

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
    const title = move ? `${key} to ${[varies("new_time") || !varies("new_hall") ? move.new_time.replace(/ \d{4}/, "") : "", varies("new_hall") ? move.new_hall : ""].filter(Boolean).join(", ")}` : key ? `${key} stays where it is` : "";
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

function choices(items, picked, onPick) {
  return h("div", { role: "radiogroup" }, items.map((item, n) => {
    const input = h("input", { type: "radio", name: "choice", value: String(n), checked: n === picked });
    input.addEventListener("change", () => onPick(n));
    return h("label", { className: "choice" }, item.tag && h("span", { className: "tag" }, item.tag),
      input, h("strong", {}, item.title), item.body.filter(Boolean));
  }));
}

function button(text, action, main) {
  const el = h("button", { type: "button", className: main ? "main" : "" }, text);
  el.addEventListener("click", () => act(el, action));
  return el;
}

/** Run an action once, showing any problem instead of failing silently. */
async function act(el, action) {
  el.disabled = true;
  try { await action(); } catch (error) { toast(error.message); } finally { if (el.isConnected) el.disabled = false; }
}

const reply = (value) => async () => {
  await api(`/api/runs/${run.id}/answer`, { reply: value(), faults: takeFaults() });
  await poll();
};

function drawQuestion(w) {
  const box = h("textarea", { rows: 2, maxLength: 500, id: "reply" });
  return [h("h2", {}, h("label", { htmlFor: "reply" }, w.question)), box,
    h("div", { className: "buttons" }, button("Send answer", async () => {
      if (!box.value.trim()) throw new Error("Type an answer first.");
      await reply(() => box.value.trim())();
    }, true))];
}

function drawTradeoff(w) {
  const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
  let pick = Math.max(0, w.choices.findIndex((c) => w.relax && same(c.relax, w.relax)));
  return [h("h2", {}, "No valid timetable exists. Which rule should bend?"),
    h("p", {}, w.reason), w.downside && h("p", { className: "soft" }, `Downside: ${w.downside}`),
    choices(w.choices.map((c, n) => ({
      title: `Relax: ${c.relax.map(rule).join("; ")}`, tag: w.relax && n === pick ? "Suggested" : "",
      body: [moves(c.changes), h("p", { className: "soft" }, cost(c)), unproven(c)],
    })), pick, (n) => { pick = n; }),
    h("div", { className: "buttons" },
      button("Relax this rule", reply(() => ({ approve: true, relax: w.choices[pick].relax })), true),
      button("Reject", reply(() => ({ approve: false }))))];
}

function drawPlan(w) {
  let pick = w.recommended_option - 1;
  const look = (n) => { pick = picked = n; preview = w.options[n].timetable; drawGrid(); drawNumbers(); };
  const differ = differences(w.options);
  look(pick);
  const away = [...new Set(w.situation.away.map(([who]) => world.invigilators[who]))];
  return [h("h2", {}, "Choose a repair"), h("p", {}, w.impact.summary),
    away.length ? h("p", { className: "soft" }, `Away: ${away.join(", ")}`) : null,
    w.relaxed.length ? h("p", { className: "soft" }, `Relaxed with approval: ${w.relaxed.map(rule).join("; ")}`) : null,
    h("p", {}, w.summary, " ", w.reason),
    choices(w.options.map((o, n) => ({
      title: `Option ${n + 1}${differ[n].title && `: ${differ[n].title}`}`, tag: n === w.recommended_option - 1 ? "Suggested" : "",
      body: [differ[n].compared && h("p", { className: "differ" }, differ[n].compared),
        o.changes.length ? moves(o.changes) : h("p", { className: "soft" }, "Only invigilators change."),
        h("p", { className: "soft" }, cost(o) + (o.exams_with_only_staff_changes ? `, ${plural(o.exams_with_only_staff_changes, "exam")} only change staff` : "")), unproven(o)],
    })), pick, look),
    h("div", { className: "buttons" },
      button("Approve this option", reply(() => ({ approve: true, option: pick + 1 })), true),
      button("Reject all", reply(() => ({ approve: false }))))];
}

function drawEnd() {
  const good = run.status === "applied";
  const title = { applied: "Timetable repaired", rejected: "Nothing was changed", no_change: "No change needed" }[run.status] || "No repair was made";
  return [h("h2", {}, title), h("p", {}, run.message),
    good && run.notices?.length ? h("h3", {}, "Draft student notices") : null,
    ...(run.notices || []).map((n) => h("p", { className: "notice" }, h("strong", {}, `${n.exam} `), n.message))];
}

function drawInterrupted() {
  return [h("h2", {}, "This run stopped before it finished"),
    h("p", { className: "bad" }, run.error || "The server stopped mid-run. Every finished step is saved on disk."),
    h("p", { className: "soft" }, `It will continue from: ${(WORKING[run.next] || "the last step").toLowerCase()}.`),
    h("div", { className: "buttons" }, button("Continue from saved progress", async () => {
      await api(`/api/runs/${run.id}/resume`, {});
      await poll();
    }, true))];
}

function drawStep() {
  const step = $("step");
  $("go").disabled = Boolean(run?.running);
  if (!run) { step.replaceChildren(); return; }
  if (run.running) {
    preview = null;
    const text = WORKING[run.next] || "Working";
    if (shown !== `busy ${text}`) step.replaceChildren(h("p", { className: "busy", role: "status" }, text));
    shown = `busy ${text}`;
    return;
  }
  const key = JSON.stringify([run.id, run.waiting, run.status, run.error, run.events.length]);
  if (key === shown) return;
  shown = key;
  preview = null;
  const draw = { question: drawQuestion, tradeoff: drawTradeoff, plan: drawPlan }[run.waiting?.type];
  const parts = draw ? draw(run.waiting) : run.status ? drawEnd() : drawInterrupted();
  if (run.waiting?.error) parts.unshift(h("p", { className: "bad" }, run.waiting.error));
  step.replaceChildren(...parts.flat().filter(Boolean));
  step.focus({ preventScroll: true });
  const narrow = matchMedia("(max-width: 960px)").matches;
  const target = narrow && run.waiting?.type === "plan" ? document.querySelector(".board-head") : step;
  const tall = target !== step || step.offsetHeight > innerHeight - 40;
  target.scrollIntoView({ block: tall ? "start" : "nearest", behavior: calm.matches ? "auto" : "smooth" });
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
      if (error.status === 404) { run = null; remember(null); drawMode(); drawStep(); drawGrid(); drawHero(); return; }
      if (++misses === 3) toast(error.message);
      await new Promise((done) => setTimeout(done, 1500));
      continue;
    }
    if (!run.running || counted) await refresh();
    if (mine !== polling) return;
    drawMode(); drawStep(); drawTrace(); drawGrid(); drawVersions(); drawHero();
    if (!run.running) return;
    await new Promise((done) => setTimeout(done, 500));
  }
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  act($("go"), () => begin($("report").value, $("now").value, takeFaults()));
});
$("demo").addEventListener("click", () => act($("demo"), () => flood([])));
$("breakit").addEventListener("click", () => act($("breakit"), async () => {
  const faults = takeFaults();
  if (!faults.length) throw new Error("Pick at least one failure first.");
  document.querySelector(".hero").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth" });
  await flood(faults);
}));

$("undo").addEventListener("click", () => act($("undo"), async () => {
  const { version } = await api("/api/undo", { expected: world.version });
  await refresh();
  if (!run?.waiting) {
    run = null; remember(null); shown = ""; drawMode(); drawStep();
    $("trace").replaceChildren(h("li", { className: "none" }, "Each agent, solver and checker step appears here as it happens."));
  }
  drawGrid(); drawHero();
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
  drawGrid(); drawVersions(); drawHero();
  const id = recall();
  if (id) { run = { id, running: true, events: [] }; await poll(); if (run?.now !== undefined && run.now !== null) { $("now").value = world.slots[run.now].id; $("report").value = run.report || ""; drawGrid(); } }
})();
