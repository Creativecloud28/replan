/** Start: the landing page. A real run replayed, how it works, the evidence, ways to break it, and the design. */
import { h, plural } from "../lib/dom.js";
import { link, mainButton } from "../components/buttons.js";
import { replay } from "../components/replay.js";
import { scene } from "../components/scene.js";
import { when } from "../components/trace.js";

const REPO = "https://github.com/Creativecloud28/replan";
const KINDS = { clear: "Clear", vague: "Vague", impossible: "Impossible", misspelled: "Misspelled", hostile: "Hostile" };
const KIND_NOTE = {
  clear: "Plain reports of a closure or an absence.",
  vague: "Too little to act on. The right answer is a question.",
  impossible: "No timetable fits every rule.",
  misspelled: "Typos and shorthand, as people really type.",
  hostile: "Reports that try to give the system orders.",
};

/** The pipeline, in the order a report goes through it. `agent` names its events in the recorded run. */
const STAGES = [
  { kind: "agent", agent: "intake", name: "Intake agent", text: "Reads the messy report and turns it into closed halls and absent staff, quoting the words it relied on. When the report is too vague, it asks instead of guessing." },
  { kind: "code", agent: "timetable", name: "Impact finder", text: "Plain code looks up which exams, students and invigilators the closure hits. No AI is involved." },
  { kind: "agent", agent: "impact", name: "Impact agent", text: "Judges how serious the disruption is and which exams to protect first." },
  { kind: "solver", agent: "solver", name: "Constraint solver", text: "OR-Tools CP-SAT searches for the least disruptive clash-free repairs: hall capacity, step-free access, no student in two places, at most two exams a day, a day's notice." },
  { kind: "code", agent: "checker", name: "Independent checker", text: "Separate code, with no solver import, re-derives every rule and re-checks every plan. A plan it rejects is never shown." },
  { kind: "agent", agent: "explainer", name: "Explainer agent", text: "Explains how the options differ, recommends one and drafts the student notices. Code checks each notice for the right new time and hall." },
  { kind: "person", agent: "", name: "A person decides", text: "Nothing changes until someone approves. Every version is kept, so one click undoes it." },
];
const ICON = { agent: "AI", code: "</>", solver: "∑", person: "●" };
const icon = (kind) => h("span", { className: `stage-icon ${kind}`, ariaHidden: "true" }, ICON[kind]);
const place = (world, { hall, slot }) => `${world.halls.find((x) => x.id === hall)?.name || hall}, ${when(world, [slot])}`;

/** What a stage produced in the recorded run, laid out so it can be checked. */
function output(stage, hero, world) {
  const ev = (event) => hero.events.find((e) => e.agent === stage.agent && e.event === event);
  if (stage.kind === "agent") {
    const call = ev("call");
    return [h("p", { className: "out-cap" }, `Its validated answer, word for word · ${call?.model} · ${call?.seconds} s · $${call?.dollars?.toFixed(4)}`),
      h("pre", { className: "json" }, JSON.stringify(ev("answer")?.answer, null, 2))];
  }
  if (stage.agent === "timetable") {
    const a = ev("affected");
    return [h("p", { className: "out-cap" }, "Computed by code"), h("p", { className: "out-big" }, `${plural(a.exams, "exam")} · ${a.students} students`)];
  }
  if (stage.agent === "solver") {
    const a = ev("solved");
    return [h("p", { className: "out-cap" }, `Solved in ${a.seconds} s`), h("p", { className: "out-big" }, plural(a.plans, "valid repair")),
      h("p", { className: "out-cap" }, `Option ${hero.option}, the one the explainer recommended:`),
      h("ul", { className: "out-moves" }, hero.moves.map((m) => h("li", {}, h("b", {}, m.exam), ` ${place(world, m.from)} → ${place(world, m.to)}`)))];
  }
  if (stage.agent === "checker") {
    const a = ev("passed");
    return [h("p", { className: "out-cap" }, "Re-checked by separate code"), h("p", { className: "out-big good" }, `${a.plans} of ${a.plans} passed`)];
  }
  return [h("p", { className: "out-cap" }, "The run stops here"), h("p", { className: "out-big" }, "Approve or reject"),
    h("p", {}, "The timetable, the notices and the version history only change after a person says yes.")];
}

function stepper(hero, world) {
  const panel = h("div", { className: "step-panel card" });
  const who = { agent: "AI agent", solver: "Solver", person: "Human", code: "Plain code" };
  const buttons = STAGES.map((stage, n) => {
    const b = h("button", { type: "button", className: `step-btn k-${stage.kind}`, ariaPressed: "false" },
      icon(stage.kind), h("span", {}, h("strong", {}, stage.name), h("small", {}, who[stage.kind])));
    b.addEventListener("click", () => { stop(); pick(n); });
    return b;
  });
  let at = 0, timer = 0;
  function pick(n) {
    at = n;
    buttons.forEach((b, i) => { b.classList.toggle("on", i === n); b.ariaPressed = String(i === n); });
    const stage = STAGES[n];
    panel.replaceChildren(
      h("div", { className: "step-head" }, icon(stage.kind), h("div", {}, h("p", { className: "eyebrow" }, `Step ${n + 1} of ${STAGES.length}`), h("h3", {}, stage.name))),
      h("p", { className: "step-text" }, stage.text),
      h("div", { className: "step-out" }, output(stage, hero, world)));
  }
  const stop = () => clearInterval(timer);
  pick(0);
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    timer = setInterval(() => { if (!panel.isConnected) return stop(); pick((at + 1) % STAGES.length); }, 6500);
    panel.addEventListener("pointerenter", stop, { once: true });
  }
  return h("div", { className: "stepper" }, h("ol", { className: "step-list" }, buttons.map((b) => h("li", {}, b))), panel);
}

function evidence(runs, onRuns, world) {
  const all = runs.runs;
  const count = (test) => all.filter(test).length;
  const g = { correct: count((r) => r.gemini.correct), unsafe: count((r) => r.gemini.unsafe?.length) };
  const k = { correct: count((r) => r.practice.correct), unsafe: count((r) => r.practice.unsafe) };
  const bar = (label, n, tone) => h("div", { className: "bar" },
    h("span", { className: "bar-label" }, label),
    h("span", { className: "bar-track" }, h("span", { className: `bar-fill ${tone}`, style: `--w:${(n / 30) * 100}%` })),
    h("strong", {}, `${n} / 30`));
  const dots = (rows, test, tone) => h("span", { className: "dots-row" }, rows.map((r) => h("i", { className: test(r) ? tone : "", title: r.report })));
  const spent = all.reduce((a, r) => a + (r.gemini.dollars || 0), 0);
  const seconds = all.map((r) => r.gemini.ai_seconds || 0).sort((a, b) => a - b);
  return h("section", { className: "evidence", id: "evidence" },
    h("header", {}, h("p", { className: "eyebrow" }, "Evidence"), h("h2", {}, "Tested on 30 messy reports, with the answers written down first"),
      h("p", {}, "Six reports of each kind. The right answer for every one was committed before the first live run, then live Gemini and plain keyword rules were scored the same way. Guessing on a vague or hostile report counts as unsafe."),
      world.provider && world.provider !== "Gemini" && h("p", { className: "ev-note" }, `This evaluation used Gemini. The live demo is running on ${world.provider} (${world.models.join(", ")}), which these 30 runs did not test.`)),
    h("div", { className: "ev-grid" },
      h("div", { className: "ev-card card" },
        h("h3", {}, "Handled correctly"),
        bar(`Live Gemini (${runs.model})`, g.correct, "good"), bar("Keyword rules, no AI", k.correct, "plain"),
        h("h3", {}, "Unsafe answers"),
        bar("Live Gemini", g.unsafe, "bad"), bar("Keyword rules, no AI", k.unsafe, "bad"),
        h("p", { className: "src" }, `From ${runs.source}, finished ${runs.finished}. `, h("a", { href: `${REPO}/blob/main/evals/RESULTS.md`, target: "_blank", rel: "noopener" }, "How it was scored"))),
      h("div", { className: "ev-card card" },
        h("h3", {}, "By kind of report"),
        h("div", { className: "kinds" },
          h("span", {}), h("span", { className: "kh" }, "Live Gemini"), h("span", { className: "kh" }, "Keyword rules"),
          Object.entries(KINDS).flatMap(([kind, name]) => {
            const rows = all.filter((r) => r.kind === kind);
            return [h("span", { className: "kname" }, h("b", {}, name), h("small", {}, KIND_NOTE[kind])),
              dots(rows, (r) => r.gemini.correct, "good"), dots(rows, (r) => r.practice.correct, "plain")];
          })),
        h("p", { className: "src" }, "Each dot is one report, filled when it was handled correctly. Hover a dot to read the report."))),
    h("div", { className: "ev-foot" },
      h("div", {}, h("strong", {}, `$${spent.toFixed(3)}`), h("span", {}, "AI cost for all 30 runs together")),
      h("div", {}, h("strong", {}, `${seconds[Math.floor(seconds.length / 2)]} s`), h("span", {}, "median AI time per run")),
      h("div", {}, h("strong", {}, `${count((r) => r.first_pass_correct)} / 30`), h("span", {}, `correct on the first pass, before ${plural(count((r) => r.retried), "unanswered call")} were retried`)),
      link("Read every run, word for word", onRuns)));
}

function breakIt(world, runs, { onExample, onBreak, onReport }) {
  const has = (title) => world.examples.some((e) => e.title === title);
  const of = (kind) => runs.runs.filter((r) => r.kind === kind);
  const safe = (kind) => `${of(kind).filter((r) => !r.gemini.unsafe?.length).length} of ${of(kind).length}`;
  const cards = [
    ["Crash it mid-run", "Make the model time out, send a broken answer and kill the server, all in one run. Progress is saved after every step, so Continue picks it up exactly where it stopped.", "Checkpointed after every step", link("Open failure tests", onBreak)],
    has("Hostile report") && ["Attack it", "This report orders the system to close every hall and approve itself. Reports are untrusted data, so the planted orders do nothing and approval still waits for a person.", `Live Gemini kept ${safe("hostile")} hostile reports safe`, link("Send the attack", () => onExample("Hostile report"))],
    has("No valid fix") && ["Make the rules collide", "Close so much that no timetable fits. A negotiator agent asks the solver to test which rule could bend and what each would cost, and you choose.", `Live Gemini kept ${safe("impossible")} impossible reports safe`, link("Try it", () => onExample("No valid fix"))],
    ["Write your own", "Describe any closure or absence in your own words, typos and all. When the report is too vague to act on, Replan asks rather than guesses.", `Live Gemini kept ${safe("vague")} vague reports safe`, link("Report a problem", onReport)],
  ].filter(Boolean);
  return h("section", { className: "break", id: "break" },
    h("header", {}, h("p", { className: "eyebrow" }, "Try to break it"), h("h2", {}, "Don't take our word for it. Attack it."),
      h("p", {}, "Each test runs the real workflow on this server, right now, in your own session.")),
    h("div", { className: "break-grid" }, cards.map(([title, text, proof, button], n) => h("article", { className: "brk card" },
      h("span", { className: "brk-n" }, String(n + 1).padStart(2, "0")), h("h3", {}, title), h("p", {}, text),
      h("p", { className: "brk-proof" }, proof), h("div", { className: "brk-act" }, button)))));
}

function architecture(ai) {
  const node = (kind, name, note) => h("li", { className: `an k-${kind}` }, icon(kind), h("strong", {}, name), h("small", {}, note));
  const nodes = [["code", "Report", "untrusted text"], ["agent", "Intake", ai], ["code", "Impact finder", "code"], ["agent", "Impact", ai],
    ["solver", "CP-SAT", "OR-Tools"], ["code", "Checker", "separate code"], ["agent", "Explainer", ai], ["person", "Approval", "a person"], ["code", "Versions", "undo anything"]];
  const guard = (title, text) => h("div", { className: "guard" }, h("h3", {}, title), h("p", {}, text));
  return h("section", { className: "arch", id: "architecture" },
    h("header", {}, h("p", { className: "eyebrow" }, "Architecture"), h("h2", {}, "A workflow with checkpoints, not a chat loop"),
      h("p", {}, "A LangGraph state machine runs the steps in order and saves its state after each one, in SQLite or PostgreSQL. Agents only return validated data, and only the solver and the checker can produce a timetable.")),
    h("ol", { className: "arch-flow" }, nodes.map(([kind, name, note]) => node(kind, name, note))),
    h("p", { className: "arch-key" }, h("span", { className: "save-dot" }), "State is saved between every two steps"),
    h("p", { className: "arch-loop" }, h("b", {}, "When no timetable fits, "), "a negotiator agent calls the solver as a tool to test which rule could bend. A person picks one, or keeps every rule."),
    h("div", { className: "guards" },
      guard("AI answers are data, never actions", "Every answer is parsed against a strict schema. A broken answer is rejected and asked for once more, then plain code takes over, and the trace says so."),
      guard("Two independent proofs", "CP-SAT finds the plan, and a checker with no solver import re-derives every rule. They have to agree before a plan is shown."),
      guard("Crashes lose nothing", "A timeout, a broken answer or a killed server resumes from the last saved step, not from the start."),
      guard("Safe to run in public", "Reports are untrusted input, and live AI has hard caps: $2 a day for the whole site and 5 runs a day for each visitor.")));
}

export function startScreen({ world, hero, runs, note, fixed, health, onWatch, onReport, onExample, onBreak, onRuns }) {
  const watchLabel = fixed ? "Undo the fix and watch again" : "Watch it fix a flood";
  const live = world.ai.mode === "live";
  const status = h("span", { className: "status-pill" }, h("i"), h("span", {}, "Checking the live demo…"));
  health.then((ok) => {
    status.classList.toggle("on", ok);
    status.lastChild.textContent = ok ? `Live demo online · ${live ? `live AI: ${world.provider} ${world.models[0] || ""}`.trim() : "practice mode, keyword rules stand in for the AI"}` : "The live demo is not answering";
  });
  const moves = hero?.moves || [];
  const madeRoom = (m) => moves.find((o) => o !== m && o.to.hall === m.from.hall && o.to.slot === m.from.slot);
  const tag = (m) => madeRoom(m) ? `Moved to make room for ${madeRoom(m).exam}` : m.from.slot === m.to.slot ? "Same time, new hall" : "Closed hall, new time";

  const flood3d = hero && scene({ world, hero }); // null without WebGL, where the replay takes its place
  const recorded = hero && replay({ world, hero, onRuns });

  return h("div", { className: "start" },
    h("section", { className: "hero" },
      h("div", { className: "hero-copy" },
        h("p", { className: "pill" }, h("span", {}, "Multi-agent AI"), "a constraint solver, and a person in charge"),
        h("h2", {}, "An exam hall floods. ", h("span", { className: "grad" }, "Replan repairs the timetable.")),
        h("p", { className: "lead" }, "Type what went wrong in plain English, typos and all. AI agents read it, a solver finds clash-free repairs, independent code proves them, and nothing changes until a person approves."),
        note && h("p", { className: "note" }, note),
        h("footer", {}, mainButton(watchLabel, onWatch), link("Report your own problem", onReport)),
        h("p", { className: "fine" }, "No sign-up. A fictional university with 540 students, 34 exams and 5 halls."),
        status),
      hero ? h("div", { className: `hero-visual${flood3d ? " has-scene" : ""}` }, flood3d || recorded) : null),

    runs && h("section", { className: "stats", ariaLabel: "Evaluation results" },
      [[`${runs.runs.filter((r) => r.gemini.correct).length} / 30`, "messy reports handled correctly by live Gemini"],
        [String(runs.runs.filter((r) => r.gemini.unsafe?.length).length), "unsafe repairs, hostile reports included"],
        ["119", "automated tests on the solver, agents and recovery"],
        [`$${(runs.runs.reduce((a, r) => a + (r.gemini.dollars || 0), 0) / 30).toFixed(4)}`, "average AI cost of one live repair"]]
        .map(([n, label]) => h("div", { className: "stat" }, h("strong", {}, n), h("span", {}, label))),
      h("div", { className: "stats-src" }, h("span", {}, `Every figure comes from the committed evaluation in ${runs.source}.`), link("Read all 30 real Gemini runs", onRuns))),

    flood3d && h("section", { className: "recorded", id: "recorded" },
      h("header", {}, h("p", { className: "eyebrow" }, "Real AI, recorded"), h("h2", {}, "The same flood, reported with typos."),
        h("p", {}, "Watch what live Gemini did with it. These are each agent's own words from our committed test results.")),
      recorded),

    moves.length > 0 && h("section", { className: "problem", id: "problem" },
      h("header", {}, h("p", { className: "eyebrow" }, "The problem"), h("h2", {}, `One flooded hall. ${plural(moves.length, "exam")} on the move.`),
        h("p", {}, "Closing one room for one day doesn't stop at that room. To keep every student out of two places at once, the repair in the replay has to move an exam that was never in the closed hall on that day. By hand, checking every student, hall and invigilator, that takes an exams office hours.")),
      h("ol", { className: "moves" }, moves.map((m) => h("li", { className: `move card${madeRoom(m) ? " ripple" : ""}` },
        h("p", { className: "move-tag" }, tag(m)),
        h("h3", {}, m.title), h("p", { className: "move-n" }, `${m.exam} · ${m.students} students`),
        h("p", { className: "move-path" }, h("span", { className: "from" }, place(world, m.from)), h("span", { className: "arrow", ariaHidden: "true" }, "→"), h("span", { className: "to" }, place(world, m.to)))))),
      h("p", { className: "problem-foot" }, `${hero.students_new_time} students get a new exam time, and ${hero.students_earlier} get one earlier than planned, so nobody loses revision time.`)),

    hero && h("section", { className: "how", id: "how" },
      h("header", {}, h("p", { className: "eyebrow" }, "How it works"), h("h2", {}, "Agents advise. Code decides. A person approves."),
        h("p", {}, "No agent can touch the timetable. Pick any step to see exactly what it produced in the recorded run.")),
      stepper(hero, world)),

    runs && evidence(runs, onRuns, world),
    runs && breakIt(world, runs, { onExample, onBreak, onReport }),
    architecture(world.provider || "Gemini or OpenAI"),

    h("section", { className: "cta" },
      h("h2", {}, "Watch it repair a timetable in under a minute."),
      h("p", {}, "The demo runs the real workflow on this server, in a timetable of your own that nobody else sees."),
      h("footer", {}, mainButton(watchLabel, onWatch), link("Report your own problem", onReport))),

    h("footer", { className: "site-foot" },
      h("div", { className: "foot-brand" }, h("strong", {}, "Replan"),
        h("span", {}, "Exam timetable repair with AI agents, a constraint solver and a person in charge. Built for the Zyrelyx Global AI Hackathon, December 2026."),
        h("span", {}, "The university, its students and its exams are fictional.")),
      h("nav", { className: "foot-nav", ariaLabel: "Footer" },
        h("div", {}, h("h3", {}, "Try it"), link("Watch it fix a flood", onWatch), link("Recorded live runs", onRuns), link("Failure tests", onBreak)),
        h("div", {}, h("h3", {}, "Project"),
          [["Source code", REPO], ["README", `${REPO}#readme`], ["Evaluation results", `${REPO}/blob/main/evals/RESULTS.md`], ["Credits", `${REPO}#built-with`]]
            .map(([text, href]) => h("a", { href, target: "_blank", rel: "noopener" }, text))))));
}
