/** Load your own timetable, or take this one away as a spreadsheet file. */
import { h, plural } from "../lib/dom.js";
import { link } from "./buttons.js";

/** A plain link, so the browser saves the file. */
export const download = (text) => h("a", { className: "text", href: "/api/timetable.csv", download: "replan-timetable.csv" }, text);

export function ownTimetable({ world, onLoad, onSample }) {
  const input = h("input", { type: "file", accept: ".csv,text/csv", hidden: true });
  const said = h("p", { className: "own-said", hidden: true });
  said.setAttribute("role", "alert");
  const box = h("section", { className: "own" });
  async function take(file) {
    if (!file) return;
    said.hidden = true;
    box.classList.add("reading");
    try { await onLoad(await file.text()); } catch (error) { said.textContent = error.message; said.hidden = false; } finally { box.classList.remove("reading"); input.value = ""; }
  }
  input.addEventListener("change", () => take(input.files[0]));
  box.addEventListener("dragover", (e) => { e.preventDefault(); box.classList.add("over"); });
  box.addEventListener("dragleave", () => box.classList.remove("over"));
  box.addEventListener("drop", (e) => { e.preventDefault(); box.classList.remove("over"); take(e.dataTransfer.files[0]); });
  box.append(
    h("div", {}, h("h3", {}, world.own ? "This is your timetable" : "Use your own timetable"),
      h("p", {}, world.own ? `${plural(Object.keys(world.exams).length, "exam")}, ${plural(world.students, "student")} and ${plural(world.halls.length, "hall")}. Only this browser can see it.`
        : "Download the sample, put in your own halls, staff and exams in any spreadsheet program, and load it back. Use student numbers, not names. Only your browser will see it.")),
    h("div", { className: "acts" }, link(world.own ? "Load another file" : "Load a CSV file", async () => input.click()), world.own && link("Back to the sample", onSample), download(world.own ? "Download it as it is now" : "Download the sample")),
    input, said);
  return box;
}
