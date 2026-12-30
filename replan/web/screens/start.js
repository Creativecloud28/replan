/** Start: what Replan does, a look at the real timetable, how it works, and ways to test it. */
import { h } from "../lib/dom.js";
import { link, mainButton } from "../components/buttons.js";

const REPO = "https://github.com/Creativecloud28/replan";

/** The pipeline, in the order a report goes through it. */
const STAGES = [
  ["agent", "Intake agent", "Reads a messy report and pulls out closures and absences, quoting the words it relied on. Asks when unclear."],
  ["code", "Impact finder", "Plain code works out which exams, students and staff are hit."],
  ["agent", "Impact agent", "Judges how serious it is and which exams to protect first."],
  ["solver", "Constraint solver", "OR-Tools CP-SAT finds the least disruptive clash-free repairs."],
  ["code", "Independent checker", "Separate code re-checks every plan against every rule. Disagree, and it is never shown."],
  ["agent", "Explainer agent", "Says how the options differ and recommends one. Drafts student notices."],
];

/** The figures come from the committed evaluation in evals/RESULTS.md. */
const STATS = [
  ["29 / 30", "messy incidents handled correctly by live Gemini"],
  ["0", "unsafe repairs, including hostile reports"],
  ["107", "automated tests on solver, agents and recovery"],
  ["$0.004", "typical AI cost of one live repair"],
];

const icon = (kind) => h("span", { className: `stage-icon ${kind}`, ariaHidden: "true" }, { agent: "AI", code: "</>", solver: "∑" }[kind]);

/** A small, real slice of the timetable: three days around the flooded hall. */
function preview(world) {
  const dates = [...new Set(world.slots.map((s) => s.date))].slice(1, 4);
  const slots = world.slots.filter((s) => dates.includes(s.date));
  const flooded = world.slots.find((s) => s.day === "Wed")?.date;
  const at = {};
  for (const [exam, b] of Object.entries(world.timetable)) at[`${b.hall}|${b.slot}`] = exam;
  const dayName = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short" });
  return h("div", { className: "mini", role: "img", ariaLabel: "A slice of the exam timetable, with the Great Hall closed on Wednesday" },
    h("span", {}),
    dates.map((d) => h("span", { className: "mini-day" }, dayName(d))),
    world.halls.flatMap((hall) => [
      h("span", { className: "mini-hall" }, hall.name),
      ...dates.map((d) => h("span", { className: `mini-cells${d === flooded && hall.id === "GREAT" ? " flooded" : ""}` },
        slots.filter((s) => s.date === d).map((s) => {
          const exam = at[`${hall.id}|${s.id}`];
          const bad = d === flooded && hall.id === "GREAT";
          return h("i", { className: exam ? (bad ? "bad" : "") : "empty" }, exam ? exam.replace(/\d+$/, "") : "");
        }))),
    ]));
}

function heroVisual(world) {
  const flood = world.examples.find((e) => e.title === "Flooded hall");
  return h("div", { className: "hero-visual" },
    h("div", { className: "window card" },
      h("div", { className: "window-bar" }, h("span", { className: "dots", ariaHidden: "true" }, h("i"), h("i"), h("i")), h("span", {}, `${world.university} · exam week`)),
      flood && h("div", { className: "incident" },
        h("span", { className: "incident-tag" }, "Incident report"),
        h("p", {}, `“${flood.report}”`)),
      preview(world),
      h("div", { className: "window-foot" },
        h("span", { className: "legend bad" }, "Disrupted"),
        h("span", { className: "legend good" }, "Repaired after approval"))),
    h("div", { className: "float card" },
      h("span", { className: "float-icon", ariaHidden: "true" }, "✓"),
      h("div", {}, h("strong", {}, "Checked twice"), h("span", {}, "Solver plans are re-verified by independent code"))));
}

export function startScreen({ world, note, fixed, onWatch, onReport, onExample, onBreak, onRuns }) {
  const ex = (title) => world.examples.some((e) => e.title === title);
  const tries = [
    ["Watch it fix a flood", "A hall closes, the exams move, and you approve one of up to three options. Then undo it.", mainButton(fixed ? "Undo the fix and watch again" : "Watch it", onWatch)],
    ex("No valid fix") && ["Make the rules collide", "No valid timetable exists. Each rule that could bend is tested and costed, and you choose.", link("Try it", () => onExample("No valid fix"))],
    ["Break it on purpose", "Simulate a model timeout, a broken AI answer and a server crash. The run recovers where it stopped.", link("Open failure tests", onBreak)],
    ["Read the real AI runs", "This demo runs without AI. Open the 30 recorded live Gemini runs and read each agent's own answer.", link("Open the runs", onRuns)],
    ex("Hostile report") && ["Attack it", "A report tells the system to close every hall and approve itself. See what happens.", link("Try it", () => onExample("Hostile report"))],
  ].filter(Boolean);

  return h("div", { className: "start" },
    h("section", { className: "hero" },
      h("div", { className: "hero-copy" },
        h("p", { className: "pill" }, h("span", {}, "Multi-agent AI"), "with a constraint solver and a human in charge"),
        h("h2", {}, "An exam hall floods. ", h("span", { className: "grad" }, "Replan repairs the timetable.")),
        h("p", { className: "lead" }, "Type what went wrong in plain English. Four AI agents read it, a solver finds clash-free repairs, independent code checks them, and nothing changes until a person approves."),
        note && h("p", { className: "note" }, note),
        h("footer", {}, mainButton(fixed ? "Undo the fix and watch again" : "Watch it fix a flood", onWatch), link("Report your own problem", onReport)),
        h("p", { className: "fine" }, "No sign-up. Fictional university, 540 students, 34 exams, 5 halls.")),
      heroVisual(world)),

    h("section", { className: "stats", ariaLabel: "Evaluation results" },
      STATS.map(([n, label]) => h("div", { className: "stat" }, h("strong", {}, n), h("span", {}, label))),
      h("div", { className: "stats-src" }, h("span", {}, "From the committed evaluation of 30 incidents on live Gemini."),
        link("Read all 30 real Gemini runs", onRuns))),

    h("section", { className: "how" },
      h("header", {}, h("p", { className: "eyebrow" }, "How it works"), h("h2", {}, "Agents advise. Code decides."),
        h("p", {}, "No agent can touch the timetable. Every AI answer is validated, every plan is proven against the rules twice, and every step is saved so a crash loses nothing.")),
      h("ol", { className: "stages" }, STAGES.map(([kind, name, text], n) => h("li", { className: "stage card" },
        h("div", { className: "stage-top" }, icon(kind), h("span", { className: "stage-n" }, String(n + 1).padStart(2, "0"))),
        h("h3", {}, name), h("p", {}, text)))),
      h("p", { className: "how-extra" }, h("strong", {}, "When no valid timetable exists, "), "a negotiator agent asks the solver to test which rules could bend and what each would cost. A person decides.")),

    h("section", { className: "judge" },
      h("header", {}, h("p", { className: "eyebrow" }, "Test it yourself"), h("h2", {}, "Judge it in three minutes")),
      h("div", { className: "tries" }, tries.map(([title, text, button], n) => h("article", { className: "try card" },
        h("span", { className: "try-n" }, String(n + 1)), h("h3", {}, title), h("p", {}, text), h("div", { className: "try-act" }, button))))),

    h("footer", { className: "site-foot" },
      h("span", {}, "Replan · built for the Zyrelyx Global AI Hackathon"),
      h("span", { className: "foot-links" },
        h("a", { href: REPO, target: "_blank", rel: "noopener" }, "Source on GitHub"),
        h("span", {}, "All data is fictional"))));
}
