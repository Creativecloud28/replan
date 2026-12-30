/** The timetable. Water is a closed hall, yellow is disrupted, green is repaired, and everything else is grey. */
import { h } from "../lib/dom.js";
import { codeParts } from "../lib/words.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const WORDS = { from: ", moves from here", to: ", new place", "": "" };

function examTile(world, exam, kind) {
  const el = h("span", { className: `exam ${kind}`, title: `${world.exams[exam].title}, ${world.exams[exam].students} students${WORDS[kind]}` },
    h("b", {}, codeParts(exam)[0]), " ", h("b", {}, codeParts(exam)[1]));
  el.dataset.exam = exam;
  return el;
}

/** timetable: where everything is. after: where it would go. closed: [[hall, slot]]. now: the current slot's number. */
export function timetable({ world, closed, after, now }) {
  const shut = new Set(closed.map(([hall, slot]) => `${hall}|${slot}`));
  const cells = {};
  const put = (booking, exam, kind) => (cells[`${booking.hall}|${booking.slot}`] ??= []).push([exam, kind]);
  for (const [exam, before] of Object.entries(world.timetable)) {
    const next = after?.[exam];
    if (next && (next.slot !== before.slot || next.hall !== before.hall)) {
      put(before, exam, "from");
      put(next, exam, "to");
    } else put(before, exam, "");
  }
  const days = [...new Set(world.slots.map((s) => s.date))];
  const starts = (n) => n === 0 || world.slots[n - 1].date !== world.slots[n].date;
  const table = h("table", {},
    h("thead", {},
      h("tr", {}, h("td", { rowSpan: 2 }), days.map((d) => h("th", { className: "day", colSpan: world.slots.filter((s) => s.date === d).length, scope: "colgroup" },
        new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long" })))),
      h("tr", {}, world.slots.map((s) => h("th", { scope: "col" }, s.start)))),
    h("tbody", {}, world.halls.map((hall) => h("tr", {},
      h("th", { scope: "row" }, hall.name.replace(/ (?=\d+$)/, "\u00a0")),
      world.slots.map((s, n) => {
        const key = `${hall.id}|${s.id}`, here = cells[key] || [];
        const cell = h("td", { className: [starts(n) && "day", s.index < now && "past", shut.has(key) && "closed"].filter(Boolean).join(" ") },
          h("div", { className: "cell" }, shut.has(key) && !here.length && h("span", { className: "shut" }, "Closed"), here.map(([exam, kind]) => examTile(world, exam, kind))));
        cell.dataset.key = key;
        return cell;
      })))));
  const scroll = h("div", { className: "scroll", tabIndex: 0, role: "region", ariaLabel: "Exam timetable" }, table);
  const has = (what) => Boolean(table.querySelector(what));
  return h("div", { className: "timetable" }, dayTabs(world, days, table, scroll), scroll,
    h("ul", { className: "key" }, has(".closed") && h("li", { className: "k-wet" }, "Hall closed"), has(".closed .exam, .from") && h("li", { className: "k-bad" }, "Disrupted"), has(".to") && h("li", { className: "k-good" }, "Repaired")));
}

/** Phones show one day at a time. Dots say which days hold a disruption or a repair. */
function dayTabs(world, days, table, scroll) {
  const cellsOf = (date) => [...table.querySelectorAll("tbody td")].filter((td) => world.slots.find((s) => td.dataset.key.endsWith(`|${s.id}`)).date === date);
  return h("div", { className: "days", role: "group", ariaLabel: "Go to a day" }, days.map((d) => {
    const cells = cellsOf(d), has = (what) => cells.some((td) => td.matches(what));
    const el = h("button", { type: "button" }, new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short" }),
      h("span", {}, has(".closed, :has(.from)") && h("i", { className: "bad", title: "Disrupted" }), has(":has(.to)") && h("i", { className: "good", title: "Repaired" })));
    el.addEventListener("click", () => showDay(scroll, cells[0]));
    return el;
  }));
}

function showDay(scroll, cell, smooth = true) {
  scroll.scrollTo({ left: cell.offsetLeft - scroll.querySelector("tbody th").offsetWidth, behavior: smooth && !calm.matches ? "smooth" : "auto" });
}

export function showFirstProblem(view) {
  const cell = view.querySelector("td.closed, td:has(.from)");
  const day = cell && [cell, ...previous(cell)].find((td) => td.classList.contains("day"));
  if (day) showDay(view.querySelector(".scroll"), day, false);
}
const previous = (el) => { const all = []; while ((el = el.previousElementSibling)) all.push(el); return all; };

/** The hall closes: water rises in one slot after another. */
export function animateClosing(view) {
  if (calm.matches) return;
  view.querySelectorAll("td.closed").forEach((td, n) => {
    td.animate([{ clipPath: "inset(100% 0 0 0)" }, { clipPath: "inset(0)" }], { duration: 800, delay: n * 220, easing: "cubic-bezier(.3, .7, .1, 1)", fill: "backwards", pseudoElement: "::before" });
  });
}

/** Slide one exam from its old place to its new one. */
export async function animateMove(view, exam) {
  const from = view.querySelector(`.exam.from[data-exam="${exam}"]`), to = view.querySelector(`.exam.to[data-exam="${exam}"]`);
  if (!from || !to) return;
  to.classList.remove("not-yet");
  if (calm.matches) return;
  const scroll = view.querySelector(".scroll"), day = (el) => [el.closest("td"), ...previous(el.closest("td"))].find((td) => td.classList.contains("day"));
  if (scroll.scrollWidth > scroll.clientWidth + 1) { // a phone can't show both days, so follow the exam
    showDay(scroll, day(to));
    await to.animate([{ opacity: 0, transform: "scale(.7)" }, { opacity: 1, transform: "none" }], { duration: 500, delay: 400, fill: "backwards" }).finished;
    return;
  }
  const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
  to.style.zIndex = 3;
  await to.animate([{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: "none" }],
    { duration: 1100, easing: "cubic-bezier(.4, 0, .1, 1)" }).finished;
  to.style.zIndex = "";
}
export const holdMoves = (view) => { if (!calm.matches) view.querySelectorAll(".exam.to").forEach((el) => el.classList.add("not-yet")); };
