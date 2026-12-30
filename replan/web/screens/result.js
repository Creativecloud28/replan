/** Result: before and after, then the notices. */
import { h, plural } from "../lib/dom.js";
import { cost } from "../lib/options.js";
import { dayTime, examName, WORKING } from "../lib/words.js";
import { link, mainButton } from "../components/buttons.js";

const TITLES = { rejected: "Nothing was changed", no_change: "No change is needed", impossible: "No repair is possible", stale: "The timetable changed first" };

/** Before and after, with the parts that change in ink and blue. */
function changeRow(world, c) {
  const place = (time, hall, kind) => h("td", { className: kind }, h("span", {}, dayTime(time)), " ", h("span", {}, hall));
  return h("tr", {}, h("th", { scope: "row" }, examName(world, c.exam)), place(c.old_time, c.old_hall, "before"), place(c.new_time, c.new_hall, "after"));
}

export function resultScreen({ world, run, note, onAgain, onUndo, onResume }) {
  const done = run.applied, notices = run.notices || [];
  const stopped = !run.running && !run.status;
  const title = run.running ? WORKING[run.next === "notify" ? "notify" : "apply"] : stopped ? "Stopped part-way. Nothing is lost." : done ? "Timetable repaired" : TITLES[run.status] || "No repair was made";
  const lead = done ? `${done.changes.length ? `${plural(done.changes.length, "exam")} moved. ` : ""}${cost(done)}.` : run.running || stopped ? "" : run.message;
  return h("div", { className: `result${run.running ? " busy" : !done ? " empty" : ""}` },
    h("header", {}, h("h2", {}, title), [lead, note].filter(Boolean).map((text) => h("p", {}, text))),
    done?.changes.length > 0 && h("table", {},
      h("thead", {}, h("tr", {}, h("td", {}), h("th", { scope: "col" }, "Before"), h("th", { scope: "col" }, "After"))),
      h("tbody", {}, done.changes.map((c) => changeRow(world, c)))),
    !run.running && h("footer", {}, stopped ? mainButton("Continue", onResume) : mainButton("Start again", onAgain), done && link("Undo this change", onUndo)),
    notices.length > 0 && h("section", {}, h("h3", {}, "Student notices, not sent"), h("div", { className: "notices" }, notices.map((n) => h("p", {}, n.message)))));
}
