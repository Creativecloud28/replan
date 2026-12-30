/** Where you are: Report, Watch, Decide, Result. */
import { h } from "./dom.js";

const STEPS = ["Report", "Watch", "Decide", "Result"];

export function drawProgress(list, current) {
  const at = STEPS.indexOf(current);
  list.replaceChildren(...STEPS.map((name, n) => {
    const el = h("li", { className: n < at ? "past" : n === at ? "here" : "" }, name);
    if (n === at) el.ariaCurrent = "step";
    return el;
  }));
}
