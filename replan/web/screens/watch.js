/** Watch: the timetable on one side, and what each agent and each piece of code says on the other. */
import { h, plural } from "../lib/dom.js";
import { ordered } from "../lib/moves.js";
import { examName, examsMove, found, newPlace, problem, whyNoAi, WORKING } from "../lib/words.js";
import { agentLog } from "../components/agentlog.js";
import { link, mainButton } from "../components/buttons.js";
import { animateClosing, animateMove, holdMoves, showFirstProblem, timetable } from "../components/timetable.js";

/** The one line. Every number in it comes from this run. */
function happening({ world, run, picked }) {
  const w = run.waiting;
  if (w?.type === "plan") return `${examsMove(w.options[picked].changes.length)}. No clashes.`;
  if (w?.type === "tradeoff") return "No timetable fits every rule";
  if (!run.running) return "Stopped part-way. Nothing is lost.";
  if (run.ahead) return run.ahead === 1 ? "Yours is next. One repair is running." : `Waiting your turn. ${run.ahead} repairs are ahead.`;
  const hit = run.events.findLast((e) => e.event === "affected"), now = found(run);
  if (run.next === "assess" && now) return problem(world, now);
  if (run.next === "solve" && hit) return `Finding new places for ${plural(hit.exams, "exam")}`;
  if (run.next === "compare") { const s = run.events.findLast((e) => e.event === "solved"); if (s) return `Found ${plural(s.plans, "safe option")}`; }
  return WORKING[run.next] || "Working";
}

/** Biggest first, but an exam leaves its place before another takes it. */
const inOrder = (changes) => ordered([...changes].sort((a, b) => b.students - a.students), (c) => `${c.old_time}|${c.old_hall}`, (c) => `${c.new_time}|${c.new_hall}`);
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export function watchScreen() {
  const line = h("h2", { ariaLive: "polite" }), note = h("p", {}), buttons = h("footer", {}), board = h("div", { className: "board" });
  const log = agentLog(), report = h("p", { className: "said" });
  const view = h("div", { className: "watch" },
    h("header", {}, h("div", {}, report, line, note), buttons),
    h("div", { className: "sheet board-sheet" }, board),
    h("aside", { ariaLabel: "What each step said" }, log.view));
  let drawn = "", closedBefore = "", playing = 0, buttonsKey = "";

  /** Move the exams one at a time, saying where each one goes. */
  async function play(state, option) {
    const mine = ++playing;
    const pace = option.changes.length > 5 ? .4 : 1; // a long list goes faster
    holdMoves(board);
    await pause(500);
    for (const c of inOrder(option.changes)) {
      if (mine !== playing || !view.isConnected) return;
      line.textContent = `${examName(state.world, c.exam)} moves to ${newPlace(state.world, c)}`;
      await animateMove(board, c.exam, 1100 * pace);
      await pause(700 * pace);
    }
    if (mine === playing) { playing = 0; line.textContent = happening(state); }
  }

  function update(state, on) {
    const { world, run, picked, draft } = state;
    const w = run.waiting, now = found(run);
    const option = w?.type === "plan" ? w.options[picked] : null;
    const closed = [...world.situation.closed_halls, ...(now?.closed_halls || [])];
    const key = JSON.stringify([world.version, closed, option && picked]);
    if (key !== drawn) {
      const before = drawn;
      drawn = key;
      playing = 0;
      const today = world.slots.find((s) => s.id === draft.now)?.index ?? 0;
      board.replaceChildren(timetable({ world, closed, after: option?.timetable, now: today }));
      showFirstProblem(board);
      const shut = JSON.stringify(now?.closed_halls || []);
      if (shut !== closedBefore && shut !== "[]" && before) animateClosing(board);
      closedBefore = shut;
      if (option) play(state, option);
    }
    if (!playing) line.textContent = happening(state);
    log.update(run, world);
    const said = run.events.findLast((e) => e.event === "objected")?.said || run.report;
    report.textContent = said ? `“${said}”` : "";
    report.hidden = !said;
    view.classList.toggle("busy", run.running);
    note.textContent = whyNoAi(world, run);
    note.hidden = !note.textContent;
    const stopped = !run.running && !w;
    const k = JSON.stringify([w?.type, stopped]);
    if (k === buttonsKey) return;
    buttonsKey = k;
    buttons.replaceChildren(...[w && mainButton("See your options", on.decide), stopped && mainButton("Continue", on.resume), link("Back", on.back)].filter(Boolean));
  }
  return { view, update };
}
