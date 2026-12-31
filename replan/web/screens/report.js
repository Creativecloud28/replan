/** Report: describe the problem, or answer the one thing that was unclear. */
import { h } from "../lib/dom.js";
import { link, mainButton } from "../components/buttons.js";
import { ownTimetable } from "../components/own.js";

export function reportScreen({ world, draft, note, back, onSend, onLoad, onSample, onReal }) {
  const text = h("textarea", { id: "report", rows: 4, maxLength: 1000, value: draft.report, placeholder: world.real ? "Room 37 is flooded all day Thursday 18 January." : world.own ? "Say what happened, where and when." : "The Great Hall is flooded all day Wednesday." });
  const now = h("select", { id: "now" }, world.slots.map((s) => h("option", { value: s.id, selected: s.id === draft.now }, `${s.day} ${s.start}`)));
  const keep = () => Object.assign(draft, { report: text.value, now: now.value });
  text.addEventListener("input", keep);
  now.addEventListener("change", keep);
  const examples = world.examples.map((e) => {
    const el = h("button", { type: "button", className: "example" }, h("strong", {}, e.title), h("span", {}, e.report));
    el.addEventListener("click", () => { text.value = e.report; now.value = e.now; keep(); text.focus(); });
    return el;
  });
  return h("div", { className: "report" },
    h("h2", {}, h("label", { htmlFor: "report" }, "What has gone wrong?")),
    note && h("p", {}, note),
    h("div", { className: "field" }, text),
    h("footer", {}, mainButton("Find a repair", onSend), link(...back), h("label", { className: "now" }, "Pretend it is ", now)),
    h("section", { className: "examples" }, h("h3", {}, "Or start from one of these"), h("div", {}, examples)),
    ownTimetable({ world, onLoad, onSample, onReal }));
}

export function questionScreen({ question, error, note, onSend, back }) {
  const box = h("textarea", { id: "reply", rows: 2, maxLength: 500, ariaLabel: question, placeholder: "Type your answer" });
  return h("div", { className: "report" },
    h("header", {}, h("h2", {}, question), h("p", {}, error || "The report isn't clear enough to act on."), note && h("p", {}, note)),
    h("div", { className: "field" }, box),
    h("footer", {}, mainButton("Send answer", () => onSend(box.value.trim())), link(...back)));
}
