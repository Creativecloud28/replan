/** Load your own timetable, or take this one away as a spreadsheet file. */
import { h, plural } from "../lib/dom.js";
import { link } from "./buttons.js";

/** A plain link, so the browser saves the file. */
export const download = (text) => h("a", { className: "text", href: "/api/timetable.csv", download: "replan-timetable.csv" }, text);

const size = (world) => `${plural(world.students, "student")}, ${plural(Object.keys(world.exams).length, "exam")} and ${plural(world.halls.length, "hall")}`;

export function ownTimetable({ world, onLoad, onSample, onReal }) {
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
    h("div", {}, h("h3", {}, world.real ? "This is a real exam session" : world.own ? "This is your timetable" : "Use your own timetable"),
      h("p", {}, world.real ? [`${size(world)}, over two weeks. The enrolments, halls and exam lengths are real, from the `,
        h("a", { href: "https://orca.cardiff.ac.uk/id/eprint/11333/", target: "_blank", rel: "noopener" }, "2007 International Timetabling Competition"),
        ". It gives no names, so exams and halls are numbers, and no invigilators. We made the starting timetable. Saturday is a normal exam day."]
        : world.own ? `${size(world)}. Only this browser can see it.`
        : "Download the sample, put in your own halls, staff and exams in any spreadsheet program, and load it back. Use student numbers, not names. Only your browser will see it.")),
    h("div", { className: "acts" }, link(world.own && !world.real ? "Load another file" : "Load a CSV file", async () => input.click()), world.own && link("Back to the sample", onSample), !world.own && link("Load a real exam session", onReal), download(world.own ? "Download it as it is now" : "Download the sample")),
    input, said);
  return box;
}
