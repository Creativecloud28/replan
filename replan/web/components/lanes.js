/** The architecture as three lanes, one for each kind of actor, with a report's path drawn through them. */
import { h, svg } from "../lib/dom.js";

const LANES = [["ai", "AI agents", "may only advise"], ["code", "Plain code", "works out what is possible"], ["you", "A person", "decides what happens"]];
const NODES = [
  ["you", "Report", "Typed in plain words. Treated as untrusted text."],
  ["ai", "Intake", "Lists closures and absences, quoting its evidence."],
  ["ai", "Reviewer", "Reads the report too, and objects to mistakes."],
  ["code", "Impact finder", "Looks up the exams and students hit."],
  ["ai", "Impact", "Judges how serious it is and what to protect."],
  ["code", "Solver", "OR-Tools finds the least disruptive repairs."],
  ["code", "Checker", "Separate code tests every rule again."],
  ["ai", "Explainer", "Compares the options and drafts notices."],
  ["you", "Approval", "Approves one, objects, or rejects them all."],
  ["code", "New version", "Saved. One click undoes it."],
];

export function lanes() {
  const row = (lane) => LANES.findIndex(([id]) => id === lane) + 1;
  const nodes = NODES.map(([lane, name, text], n) => {
    const el = h("li", { className: `ln ${lane}` }, h("strong", {}, name), h("span", {}, text));
    el.style.gridColumn = n + 2; el.style.gridRow = row(lane);
    return el;
  });
  const side = h("li", { className: "ln ai side" }, h("strong", {}, "Negotiator"), h("span", {}, "Only if nothing fits. Tests which rule could bend."));
  side.style.gridColumn = 7; side.style.gridRow = 1;
  const path = svg("path", { class: "ln-path" }), loop = svg("path", { class: "ln-loop" }), saves = svg("g", { class: "ln-saves" });
  const lines = svg("svg", { class: "ln-lines", "aria-hidden": "true" }, path, loop, saves);
  const grid = h("ol", { className: "lanes" }, LANES.map(([id, name, note], n) => {
    const el = h("li", { className: `ln-lane ${id}` }, h("strong", {}, name), h("span", {}, note));
    el.style.gridRow = n + 1;
    return el;
  }), nodes.slice(0, 6), side, nodes.slice(6));
  const root = h("div", { className: "lanes-box" }, grid, lines);

  function draw() {
    if (!root.isConnected) return size.disconnect();
    const b = root.getBoundingClientRect();
    if (getComputedStyle(lines).display === "none") return;
    const at = (el) => { const r = el.getBoundingClientRect(); return { l: r.left - b.left, r: r.right - b.left, t: r.top - b.top, b: r.bottom - b.top, y: r.top - b.top + r.height / 2, x: r.left - b.left + r.width / 2 }; };
    const boxes = nodes.map(at);
    let d = ""; const dots = [];
    boxes.slice(1).forEach((to, n) => {
      const from = boxes[n];
      if (Math.abs(from.y - to.y) < 40) { d += `M${from.r} ${from.y}H${to.l}`; dots.push([(from.r + to.l) / 2, from.y]); return; }
      const down = to.y > from.y, y0 = down ? from.b : from.t, y1 = to.y, r = 12;
      // Leave through the side that faces the next lane, then run along to it.
      d += `M${from.x} ${y0}V${y1 - (down ? r : -r)}Q${from.x} ${y1} ${from.x + r} ${y1}H${to.l}`;
      dots.push([from.x, (y0 + y1) / 2]);
    });
    path.setAttribute("d", d);
    const s = at(side), solver = boxes[5];
    loop.setAttribute("d", `M${solver.x} ${solver.t}V${s.b}`);
    saves.replaceChildren(...dots.map(([x, y]) => svg("circle", { cx: x, cy: y, r: 4.5 })));
  }
  const size = new ResizeObserver(draw);
  requestAnimationFrame(() => { size.observe(root); document.fonts.ready.then(draw); });
  return root;
}
