/** Result: the repaired week, before and after, then the notices. The page turns green, the safety colour for all clear. */
import { h, plural } from "../lib/dom.js";
import { cost } from "../lib/options.js";
import { dayTime, examName, WORKING } from "../lib/words.js";
import { link, mainButton } from "../components/buttons.js";
import { download } from "../components/own.js";
import { timetable } from "../components/timetable.js";
import { week } from "../components/week.js";
import { isBig } from "../lib/window.js";

const TITLES = { rejected: "Nothing was changed", no_change: "No change is needed", impossible: "No repair is possible", stale: "The timetable changed first" };

/** Before and after. */
function changeRow(world, c) {
  const place = (time, hall, kind) => h("td", { className: kind }, h("span", {}, dayTime(world, time)), " ", h("span", {}, hall));
  return h("tr", {}, h("th", { scope: "row" }, examName(world, c.exam)), place(c.old_time, c.old_hall, "before"), place(c.new_time, c.new_hall, "after"));
}

/** The days this repair touched, as they are now. Later repairs show here too, so the marks are only on this one's exams. */
function repairedWeek(world, { changes, before }) {
  if (isBig(world)) {
    const after = Object.fromEntries(changes.map((c) => [c.exam, world.timetable[c.exam]]));
    return h("div", { className: "sheet result-week" }, timetable({ world: { ...world, timetable: { ...world.timetable, ...before } }, closed: world.situation.closed_halls, after, now: 0 }));
  }
  const days = new Set(changes.flatMap((c) => [c.old_time, c.new_time]).map((time) => time.slice(0, 3)));
  const map = week({ world, timetable: world.timetable, days: [...days], labels: true, summary: `The timetable now, with ${plural(changes.length, "moved exam")} in green` });
  map.close(world.situation.closed_halls); changes.forEach((c) => map.mark(c.exam));
  return h("div", { className: "sheet result-week" }, map.view);
}

export function resultScreen({ world, run, note, onAgain, onUndo, onResume }) {
  const done = run.applied, notices = run.notices || [];
  const stopped = !run.running && !run.status;
  const title = run.running ? WORKING[run.next === "notify" ? "notify" : "apply"] : stopped ? "Stopped part-way. Nothing is lost." : done ? "Timetable repaired" : TITLES[run.status] || "No repair was made";
  const lead = done ? `${done.changes.length ? `${plural(done.changes.length, "exam")} moved. ` : ""}${cost(done)}.` : run.running || stopped ? "" : run.message;
  return h("div", { className: `result${run.running ? " busy" : done ? " done" : " empty"}` },
    h("header", {}, h("h2", {}, title), [lead, note].filter(Boolean).map((text) => h("p", {}, text))),
    done?.changes.length > 0 && h("div", { className: "result-main" },
      h("table", {},
        h("thead", {}, h("tr", {}, h("td", {}), h("th", { scope: "col" }, "Before"), h("th", { scope: "col" }, "After"))),
        h("tbody", {}, done.changes.map((c) => changeRow(world, c)))),
      repairedWeek(world, done)),
    !run.running && h("footer", {}, stopped ? mainButton("Continue", onResume) : mainButton("Start again", onAgain), done && link("Undo this change", onUndo), done && download("Download the timetable")),
    notices.length > 0 && h("section", {}, h("h3", {}, "Student notices, not sent"), h("div", { className: "notices" }, notices.map((n) => h("p", {}, n.message)))));
}
