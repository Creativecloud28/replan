/** Where you are. Phones get "Step 3 of 4" instead of the names. */
import { h } from "./dom.js";

const STEPS = ["Report", "Watch", "Decide", "Result"];

export function drawProgress(list, current) {
  const at = STEPS.indexOf(current);
  list.hidden = at < 0;
  if (at < 0) return;
  list.replaceChildren(...STEPS.map((name, n) => {
    const el = h("li", { className: n < at ? "past" : n === at ? "here" : "" },
      h("span", { className: "num", ariaHidden: "true" }, n < at ? "✓" : String(n + 1)),
      n === at && h("span", { className: "count" }, `Step ${at + 1} of ${STEPS.length}`), h("span", { className: "name" }, name));
    if (n === at) el.ariaCurrent = "step";
    return el;
  }));
}
