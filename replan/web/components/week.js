/** A small map of the timetable: halls down, time slots across. Water marks a closed hall, yellow the
 *  place an exam leaves, and green its new one. */
import { calm, h } from "../lib/dom.js";
import { isBig, moved, windowOn } from "../lib/window.js";
import { codeParts } from "../lib/words.js";

const key = (at) => `${at.hall}|${at.slot}`;

/** `labels` writes the exam codes and names the halls. Without it, it is a picture beside words that say the same. */
export function week({ world, timetable, days, labels = false, summary = "" }) {
  const slots = world.slots.filter((s) => !days || days.includes(s.day)), names = [...new Set(slots.map((s) => s.day))];
  const cells = new Map(), tiles = new Map();
  const view = h("div", { className: `week${labels ? " labelled" : ""}` });
  view.style.setProperty("--days", names.length);
  view.setAttribute("role", "img");
  view.setAttribute("aria-label", summary || "The exam timetable");
  if (labels) view.append(h("span", {}));
  view.append(...names.map((d) => h("b", { className: "wk-day" }, d)));
  for (const hall of world.halls) {
    if (labels) view.append(h("span", { className: "wk-hall" }, hall.name));
    for (const day of names) view.append(h("span", { className: "wk-slots" }, slots.filter((s) => s.day === day).map((s) => {
      const cell = h("span", { className: "wk-cell" });
      cells.set(`${hall.id}|${s.id}`, cell);
      return cell;
    })));
  }
  for (const [exam, at] of Object.entries(timetable)) {
    const cell = cells.get(key(at));
    if (!cell) continue;
    const tile = h("i", { className: "wk-exam" }, labels && [h("b", {}, codeParts(exam)[0]), h("span", {}, codeParts(exam)[1])]);
    tiles.set(exam, tile); cell.append(tile);
  }
  /** Put an exam somewhere else, sliding it there and leaving a mark where it was. */
  function move(exam, to, slide = true) {
    const tile = tiles.get(exam), cell = cells.get(key(to));
    if (!tile || !cell) return;
    const from = tile.parentElement, a = tile.getBoundingClientRect();
    from.classList.add("left"); cell.append(tile); tile.className = "wk-exam moved";
    if (!slide || calm()) return;
    const b = tile.getBoundingClientRect();
    tile.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)`, zIndex: 3 }, { transform: `translate(${(a.left - b.left) * .4}px, ${(a.top - b.top) * .4 - 18}px) scale(1.12)`, zIndex: 3 }, { transform: "none", zIndex: 3 }], { duration: 900, easing: "cubic-bezier(.3, .7, .1, 1)" });
  }
  return {
    view, move,
    mark: (exam) => tiles.get(exam)?.classList.add("moved"),
    close: (halls) => halls.forEach(([hall, slot]) => cells.get(`${hall}|${slot}`)?.classList.add("wet")),
    hit: () => tiles.forEach((t) => { if (t.parentElement.classList.contains("wet")) t.classList.add("hit"); }),
  };
}

/** One repair as a finished picture: what closed, what moves, and where to. */
export function repairMap(world, closed, after, summary) {
  const map = week({ world: isBig(world) ? { ...world, ...windowOn(world, closed, after) } : world, timetable: world.timetable, summary });
  map.close(closed);
  for (const [exam, to] of Object.entries(after)) {
    if (moved(world.timetable[exam], to)) map.move(exam, to, false);
  }
  return map.view;
}
