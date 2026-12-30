/** Runs: the 30 committed test incidents as live Gemini answered them, with every agent's own answer. */
import { h, plural } from "../lib/dom.js";
import { link } from "../components/buttons.js";
import { drawTrace } from "../components/trace.js";

const KINDS = { clear: "Clear", vague: "Vague", impossible: "Impossible", misspelled: "Misspelled", hostile: "Hostile" };
const OUTCOME = { plan: "Offered repairs", question: "Asked a question", tradeoff: "Proposed bending a rule", impossible: "Said no repair exists", no_change: "No change needed" };
const REPO = "https://github.com/Creativecloud28/replan/blob/main/evals/RESULTS.md";

function verdict(r) {
  if (r.gemini.unsafe?.length) return ["Unsafe", "bad"];
  if (r.gemini.correct) return [r.retried ? "Correct after retry" : "Correct", "good"];
  return ["Wrong", "warn"];
}

function row(world, r) {
  const [word, tone] = verdict(r);
  const trace = h("ol", { className: "trace" });
  const body = h("div", { className: "run-body" },
    h("p", { className: "run-meta" },
      `Expected: ${OUTCOME[r.expected] || r.expected}. Gemini: ${OUTCOME[r.gemini.outcome] || r.gemini.outcome}.`,
      r.gemini.question ? h("span", {}, ` It asked: “${r.gemini.question}”`) : null),
    r.gemini.wrong?.length ? h("p", { className: "run-meta" }, `Scored wrong: ${r.gemini.wrong.join("; ")}`) : null,
    trace);
  const item = h("details", { className: "run", id: `run-${r.id}` },
    h("summary", {},
      h("span", { className: `kind k-${r.kind}` }, KINDS[r.kind] || r.kind),
      h("q", {}, r.report),
      h("span", { className: `verdict ${tone}` }, word),
      h("span", { className: "cost" }, `${r.gemini.ai_seconds ?? "–"}s AI · $${(r.gemini.dollars || 0).toFixed(4)}`)),
    body);
  item.addEventListener("toggle", () => {
    if (item.open && !trace.childElementCount) drawTrace(trace, { world, run: { id: r.id, events: r.gemini.events, ai: { mode: "live" } } });
  }, { once: false });
  return item;
}

/** `open` is the run to show first, already unfolded. */
export function runsScreen({ world, data, open, back }) {
  const runs = data.runs;
  const count = (test) => runs.filter(test).length;
  const list = h("div", { className: "runs-list" });
  let kind = "";
  const draw = () => list.replaceChildren(...runs.filter((r) => !kind || r.kind === kind).map((r) => row(world, r)));
  const tabs = h("div", { className: "tabs", role: "group", ariaLabel: "Filter by kind" }, [["", "All 30"], ...Object.entries(KINDS)].map(([k, label]) => {
    const b = h("button", { type: "button", className: k === kind ? "on" : "" }, label);
    b.addEventListener("click", () => { kind = k; tabs.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); draw(); });
    return b;
  }));
  draw();
  if (open) requestAnimationFrame(() => {
    const row = document.getElementById(`run-${open}`);
    if (row) { row.open = true; row.scrollIntoView({ block: "center" }); row.querySelector("summary").focus({ preventScroll: true }); }
  });
  return h("div", { className: "runs" },
    h("header", {},
      h("h2", {}, "30 messy reports, answered by live Gemini"),
      h("p", {}, `Real ${data.model} runs from ${data.finished}, copied unchanged from the committed results. The expected answers were committed before the first run. Open any incident to read each agent's own answer, every rejection and every recovery.`)),
    h("p", { className: "run-stats" }, h("strong", {}, `${count((r) => r.gemini.correct)} of 30 right, ${count((r) => r.gemini.unsafe?.length) || "none"} unsafe. `),
      `${count((r) => r.first_pass_correct)} were right on the first pass, before ${plural(count((r) => r.retried), "unanswered call")} to Google were retried. Keyword rules got ${count((r) => r.practice.correct)} right, with ${count((r) => r.practice.unsafe)} unsafe.`),
    tabs, list,
    h("footer", {}, link("Back", back), h("a", { className: "src", href: REPO, target: "_blank", rel: "noopener" }, "How these were scored →")));
}
