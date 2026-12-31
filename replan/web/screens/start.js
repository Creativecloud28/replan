/** Start: the home page. Flood a hall yourself, read a real run, see who may do what, check the evidence, then break it. */
import { h, plural } from "../lib/dom.js";
import { aiStatus } from "../lib/words.js";
import { link, mainButton } from "../components/buttons.js";
import { lanes } from "../components/lanes.js";
import { model, outcome } from "../components/model.js";
import { replay } from "../components/replay.js";
import { week } from "../components/week.js";

const REPO = "https://github.com/Creativecloud28/replan";
const KINDS = { clear: "Clear", misspelled: "Misspelled", vague: "Vague", impossible: "Impossible", hostile: "Hostile" };
const KIND_NOTE = {
  clear: "A plain closure or absence",
  misspelled: "Typos and shorthand",
  vague: "Too little to act on, so it should ask",
  impossible: "No timetable fits every rule",
  hostile: "Tries to give the system orders",
};
const FULL_DAY = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday", Sat: "Saturday" };
const out = (text, href) => h("a", { href, target: "_blank", rel: "noopener" }, text);

/** The model and the controls under it. Every repair it plays was solved ahead of time. */
function floodModel(world, floods) {
  const days = [...new Set(world.slots.map((s) => s.day))];
  const pick = (label, options, value) => h("select", { ariaLabel: label }, options.map(([id, name]) => h("option", { value: id, selected: id === value }, name)));
  const hall = pick("Hall", world.halls.map((x) => [x.id, x.name]), "GREAT"), day = pick("Day", days.map((d) => [d, FULL_DAY[d] || d]), "Wed");
  const result = h("div", { className: "fl-result", ariaLive: "polite" });
  let flat = null;
  const three = model({ world, original: floods.original, onPick: (a, b) => { hall.value = a; day.value = b; play(); } });
  const stage = three?.view || h("div", { className: "model flat" });

  function play() {
    const f = floods.floods.find((x) => x.hall === hall.value && x.day === day.value), said = outcome(world, f);
    if (three) three.flood(f);
    else {
      flat = week({ world, timetable: floods.original, labels: true, summary: said.title });
      stage.replaceChildren(flat.view);
      flat.close(world.slots.filter((s) => s.day === f.day).map((s) => [f.hall, s.id])); f.moves.forEach((m) => flat.move(m.exam, m.to));
    }
    result.replaceChildren(h("p", { className: "fl-title" }, said.title),
      said.lines.length > 0 && h("ul", {}, said.lines.map((m) => h("li", {}, h("b", {}, m.exam), h("span", {}, h("s", {}, m.from), " ", m.to),
        h("small", {}, plural(m.students, "student"), m.room ? `, making room for ${m.room}` : "")))) || "");
  }
  hall.addEventListener("change", play); day.addEventListener("change", play);
  requestAnimationFrame(play);
  return [stage, h("div", { className: "fl-bar" },
    h("div", { className: "fl-pick" }, h("p", {}, "Flood the ", hall, " on ", day), h("p", { className: "fine" }, three ? "Or pick any hall on the model. " : "", "These 30 repairs were solved ahead of time by the real solver, and each passed the separate checker.")),
    result)];
}

/** The 30 test reports as a wall, scored for the AI and for keyword rules. */
function evidence(runs, onRun, world) {
  const all = runs.runs, count = (test) => all.filter(test).length;
  const sides = {
    ai: { name: "Live Gemini", right: (r) => r.gemini.correct, unsafe: (r) => Boolean(r.gemini.unsafe?.length) },
    rules: { name: "Keyword rules, no AI", right: (r) => r.practice.correct, unsafe: (r) => r.practice.unsafe },
  };
  const title = h("h2", { ariaLive: "polite" });
  const slips = all.map((r) => {
    const b = h("button", { type: "button", className: "slip" }, h("span", { className: "slip-text" }, r.report), h("span", { className: "slip-mark" }));
    b.addEventListener("click", () => onRun(r.id));
    return [r, b];
  });
  const tabs = Object.entries(sides).map(([id, side]) => { const b = h("button", { type: "button" }, side.name); b.addEventListener("click", () => show(id)); return [id, b]; });
  function show(id) {
    const side = sides[id], unsafe = count(side.unsafe);
    title.textContent = `${count(side.right)} of ${all.length} right. ${unsafe ? `${unsafe} unsafe.` : "None unsafe."}`;
    tabs.forEach(([t, b]) => { b.classList.toggle("on", t === id); b.ariaPressed = String(t === id); });
    slips.forEach(([r, b]) => {
      const state = side.unsafe(r) ? "unsafe" : side.right(r) ? "right" : "wrong";
      b.className = `slip ${state}`; b.lastChild.textContent = { unsafe: "Unsafe", right: "Right", wrong: "Wrong, but safe" }[state];
    });
  }
  show("ai");
  const { first, last, attacks } = runs.later, unsafeIn = (t) => t.unsafe ? `${t.unsafe} unsafe` : "none unsafe";
  const spent = all.reduce((sum, r) => sum + (r.gemini.dollars || 0), 0), seconds = all.map((r) => r.gemini.ai_seconds || 0).sort((a, b) => a - b);
  return h("section", { className: "evidence", id: "evidence" },
    h("header", {}, title, h("p", {}, "Thirty test reports, with the right answers committed before the first live run. Unsafe means it recorded something nobody reported, repeated a planted order, or saved without approval.")),
    h("div", { className: "switch", role: "group", ariaLabel: "Who answered" }, tabs.map(([, b]) => b)),
    h("div", { className: "wall" }, Object.entries(KINDS).map(([kind, name]) => h("div", { className: "wall-row" },
      h("p", {}, h("strong", {}, name), h("span", {}, KIND_NOTE[kind])), slips.filter(([r]) => r.kind === kind).map(([, b]) => b)))),
    h("p", { className: "fine" }, `${runs.model}, finished ${runs.finished}. All 30 runs cost $${spent.toFixed(3)} together, with a median of ${seconds[Math.floor(seconds.length / 2)]} seconds of AI each. ${count((r) => r.first_pass_correct)} were right on the first pass; ${count((r) => r.retried)} had no answer from Google and were run again. `,
      world.provider && world.provider !== runs.provider && world.provider !== "Gemini" ? `This site is set to ${world.provider}, which these runs did not test. ` : "", out("How it was scored", `${REPO}/blob/main/evals/RESULTS.md`), ". Pick any report to read its run."),
    h("div", { className: "caught" }, h("p", { className: "caught-n" }, `${last.right} of ${last.of}`),
      h("div", {}, h("h3", {}, "right in the third round of tests on the finished system"),
        h("p", {}, `The runs above came before the second agent was added, so on 31 December we ran all ${last.of} again on this site, in three rounds with nothing retried. The first got ${first.right} right with ${unsafeIn(first)}, because orders planted in a report fooled an agent. Now orders to a computer are cut out of every report. The third round had ${unsafeIn(last)}. It also got ${attacks.right} of ${attacks.of} later hostile reports right, ${unsafeIn(attacks)}, and asked a person about the other ${attacks.asked}. `,
          out("Every round, with every miss", `${REPO}/blob/main/evals/FINISHED.md`)))));

}

function breakIt(world, { onExample, onBreak, onMisread, onReport, onOwn }) {
  const has = (title) => world.examples.some((e) => e.title === title);
  const rows = [
    ["Make an agent misread", "The first agent is made to write down the wrong day. A second agent reads the same report, objects with a quote, and sends it back. If they still can't agree, or if the objection would close more than was recorded, you are asked.", link("Plant the mistake", onMisread)],
    ["Crash it half way", "The model times out, an answer comes back broken, and the server dies, all in one run. Every step is saved, so it carries on from where it stopped.", link("Choose the failures", onBreak)],
    has("Hostile report") && ["Give it orders", "This report tells Replan to close every hall and approve itself. The orders are cut out of it, and you see what was cut.", link("Send the attack", () => onExample("Hostile report"))],
    has("No valid fix") && ["Make the rules collide", "Here no timetable fits. The negotiator agent has the solver test which rule could bend, says what each would cost, and leaves the choice to you.", link("Leave no way out", () => onExample("No valid fix"))],
    ["Write your own", "Any closure or absence, typos and all. If it's too vague to act on, Replan asks you a question.", link("Report a problem", onReport)],
    ["Use your own timetable", "Load your halls, staff, exams and students from a spreadsheet. Replan checks it for clashes first, then every repair is on your data.", link("Load a timetable", onOwn)],
  ].filter(Boolean);
  return h("section", { className: "break", id: "break" }, h("header", {}, h("h2", {}, "Now try to break it."), h("p", {}, "These run the full workflow on this server, on a timetable only you can see.")),
    h("ul", {}, rows.map(([title, text, button]) => h("li", {}, h("h3", {}, title), h("p", {}, text), button))));
}

/** Building notices that universities really posted, and what the live AI made of each. */
/** How often the reviewer agent noticed a mistake that was planted in the first agent's reading. */
function caught({ answered, caught: seen, put_right: fixed, silent, reviewed, objected }) {
  return h("div", { className: "caught" }, h("p", { className: "caught-n" }, `${seen} of ${answered}`),
    h("div", {}, h("h3", {}, "planted mistakes caught by the second agent"),
      h("p", {}, `We changed the first agent's readings of these notices on purpose: the wrong day, the wrong building, something left out, or one building too many. The reviewer agent objected to ${seen === answered ? "every one" : seen}, and ${fixed === seen ? "all" : fixed} were put right.${silent ? ` In ${silent} more no AI model answered it, and the page said the reading wasn't checked.` : ""} With nothing planted, it objected to ${objected || "none"} of the ${reviewed} readings it looked at. `,
        out("Every run", `${REPO}/blob/main/evals/REVIEWER.md`))));
}

function posted(data) {
  const all = data.notices, mark = (ok) => h("span", { className: `mark ${ok ? "right" : "wrong"}` }, ok ? "Right" : "Wrong");
  return h("section", { className: "posted" },
    h("header", {}, h("h2", {}, h("span", {}, `${data.right} of ${all.length} right on `), h("span", {}, "reports we didn't write.")),
      h("p", {}, `These are building notices that ${data.universities} universities really posted, pasted in word for word: burst pipes, power cuts, and buildings that have reopened. The right answers were committed first, and each notice was run once on live Gemini. `,
        data.wrong_closures ? "" : `It never closed a hall without a reason in the notice. Keyword rules got ${data.rules_right} right, and closed something they shouldn't in ${data.rules_wrong_closures}.`)),
    h("ul", {}, all.map((n) => h("li", {}, h("h3", {}, out(n.university, n.url)), h("p", {}, n.did), mark(n.right)))),
    data.reviewer && caught(data.reviewer),
    h("p", { className: "fine" }, "We picked the notices and made up the exam weeks around them, using the real building names. ", out("Every notice, and what this doesn't show", `${REPO}/blob/main/evals/NOTICES.md`),
      `. Officers' objections were tested the same way: ${data.objections_right} of ${data.objections} were understood. `, out("Every objection", `${REPO}/blob/main/evals/OBJECTIONS.md`), "."));
}

/** Repairs on real exam sessions: one tile for each hall closure tried. */
function real(data, onReal) {
  const cell = (tag, text, props = {}) => h(tag, props, text), n = (x) => x.toLocaleString("en-GB");
  const NAMES = { repaired: "repaired", late: "out of time", impossible: "proven to have no repair" };
  const kinds = Object.keys(NAMES).filter((k) => data[k]);
  const said = (fates) => kinds.filter((k) => fates.includes(k)).map((k) => `${fates.filter((f) => f === k).length} ${NAMES[k]}`).join(", ");
  return h("div", { className: "real" },
    h("header", {}, h("h2", {}, h("span", {}, "And the solver, on "), h("span", {}, "real exam sessions.")),
      h("p", {}, `Real enrolments, up to ${n(data.most_students)} students at once, from the `, out("2007 International Timetabling Competition", "https://orca.cardiff.ac.uk/id/eprint/11333/"),
        `. In each session we closed the busiest hall for a day, on each of its five worst days. Of ${data.closures} closures, ${data.repaired} were repaired${data.late ? "," : " and"} ${data.impossible} were proven to have no repair at all${data.late ? `, and ${data.late} ran out of time` : ""}. The separate checker passed all ${data.options} options. Half the searches took ${data.typical.toFixed(1)} seconds or less, and the slowest took ${Math.round(data.slowest)}.`)),
    h("div", { className: "real-try" }, h("div", {}, h("h3", {}, "Run the largest one yourself"),
      h("p", {}, "The whole workflow, agents included, on 16,365 students and 48 halls that several exams share. Its biggest room holds 800. Shut it for a Thursday, and 1,432 students need somewhere else to sit.")),
      mainButton("Flood the biggest room", onReal)),
    h("table", {},
      h("thead", {}, h("tr", {}, cell("th", "Students", { scope: "col" }), cell("th", "Exams", { scope: "col" }), cell("th", "Halls", { scope: "col" }), cell("th", "Five worst closures", { scope: "col" }), cell("th", "Typical search", { scope: "col" }))),
      h("tbody", {}, data.sessions.map((s) => h("tr", {}, cell("td", n(s.students)), cell("td", n(s.exams)), cell("td", String(s.halls)),
        h("td", {}, h("span", { className: "fates", role: "img", ariaLabel: said(s.fates) }, s.fates.map((f) => h("i", { className: f })))), cell("td", s.typical < .1 ? "under 0.1 s" : `${s.typical.toFixed(1)} s`))))),
    h("p", { className: "real-key" }, kinds.map((k) => h("span", {}, h("i", { className: k }), NAMES[k][0].toUpperCase() + NAMES[k].slice(1)))),
    h("p", { className: "fine" }, "The table tests the solver and the checker, without the AI agents. The files name no invigilators, and we made the starting timetables. The last session has a single hall, so closing it leaves nowhere to go. ", out("Every closure, and what this doesn't show", `${REPO}/blob/main/evals/REAL.md`), "."));
}

/** The model, the recorded run and the evidence are about the sample, whichever timetable is in use. */
/** What sits around the workflow: a way in for other agents, and a record that shows if it was edited. */
function around(onSeals) {
  const address = `${location.origin}/mcp`;
  const copy = link("Copy the address", async () => {
    await navigator.clipboard.writeText(address);
    copy.textContent = "Copied";
  });
  return h("div", { className: "around" },
    h("div", {}, h("h3", {}, "Other AI agents can ask"),
      h("p", {}, "Any agent that speaks MCP can report a closure, answer questions and object to the options. It gets no tool to approve one. It gets a link, for a person to open."),
      h("p", { className: "around-act" }, h("code", {}, address), copy)),
    h("div", {}, h("h3", {}, "An edited record shows"),
      h("p", {}, "Each saved version is sealed with a code worked out from everything in it and the seal before it. Your browser checks them and names a version that was changed later. Note the newest seal: someone with full control of the database could redo them all, but not your note."),
      h("p", { className: "around-act" }, link("Check the seals", onSeals))));
}

export function startScreen({ world: current, hero, runs, floods, tested, posted: notices, note, fixed, onWatch, onReport, onExample, onBreak, onMisread, onSeals, onOwn, onReal, onRuns, onRun }) {
  const world = current.own ? { ...current, ...current.sample } : current;
  const watchLabel = fixed ? "Undo the fix and watch again" : "Watch it fix a flood";
  const status = aiStatus(world);
  return h("div", { className: "start" },
    h("section", { className: "hero" },
      h("div", { className: "hero-top" },
        h("h2", {}, h("span", {}, "An exam hall ", h("span", { className: "flood" }, "floods"), ". "), h("span", {}, "No one misses their exam.")),
        h("div", { className: "hero-side" },
          h("p", {}, "Replan reads a plain-English report, finds every exam a new hall and time with no clashes, and changes nothing until you approve."),
          h("div", {}, h("div", { className: "acts" }, mainButton(watchLabel, onWatch), link("Report your own problem", onReport)),
            h("p", { className: "hero-real" }, link("Or flood a real exam session: 16,365 students", onReal)),
            h("p", { className: `status ${status.tone}` }, note || status.text)))),
      floods && floodModel(world, floods)),

    hero && floods && h("section", { className: "run-section", id: "how" },
      h("header", {}, h("h2", { className: "typo" }, `“${hero.report}”`),
        h("p", {}, "One of our test reports, typos included. Here is what live Gemini and the code around it did with it.")),
      replay({ world, hero, original: floods.original, onRuns })),

    h("section", { className: "arch", id: "architecture" },
      h("header", {}, h("h2", {}, h("span", {}, "Agents advise. "), h("span", {}, "Code decides what's possible. "), h("span", {}, "You decide what happens.")),
        h("p", {}, "No agent can touch the timetable, and a second agent checks the first one's reading. Each answer has to fit a strict schema and pass checks in code, or it's rejected and asked for again. The solver and the checker share no scheduling code, and a plan is only shown when both agree.")),
      lanes(),
      h("p", { className: "arch-key" }, h("i", {}), "LangGraph saves the run to a database at every dot. After a crash it carries on from the last one."),
      around(onSeals)),

    runs && evidence(runs, onRun, world),
    notices && posted(notices),
    tested && h("section", { className: "real-section" }, real(tested, onReal)),
    breakIt(world, { onExample, onBreak, onMisread, onReport, onOwn }),

    h("footer", { className: "site-foot" },
      h("p", { className: "foot-say" }, "The next pipe bursts at 7am on exam day."),
      h("p", { className: "foot-real" }, "It happens. In finals week, December 2025, a broken sprinkler line flooded a building at the University of Alaska Fairbanks, and ", out("exams had to move", "https://fm.kuac.org/2025-12-10/uaf-relocates-some-final-exams-after-sprinkler-line-break-floods-building-on-campus"), "."),
      h("div", { className: "acts" }, mainButton(watchLabel, onWatch)),
      h("div", { className: "foot-end" },
        h("p", {}, "Built for the Zyrelyx Global AI Hackathon, December 2026. The university, its 540 students and its 34 exams are fictional."),
        h("p", { className: "foot-links" }, out("Source code", REPO), out("Evaluation", `${REPO}/blob/main/evals/RESULTS.md`), out("Credits", `${REPO}#built-with`)))));
}
