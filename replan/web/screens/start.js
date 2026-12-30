/** Start: what Replan does, and one main button. */
import { h } from "../lib/dom.js";
import { link, mainButton } from "../components/buttons.js";

export function startScreen({ note, fixed, onWatch, onReport }) {
  return h("div", { className: "start" },
    h("h2", {}, "An exam hall floods. Replan repairs the timetable."),
    h("p", {}, "You get clash-free options in seconds. Nothing changes until you approve."),
    note && h("p", {}, note),
    h("footer", {}, mainButton(fixed ? "Undo the fix and watch again" : "Watch it fix a flood", onWatch), link("Report your own problem", onReport)));
}
