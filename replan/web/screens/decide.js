/** Decide: the options side by side, and one button to approve the picked one. */
import { h } from "../lib/dom.js";

function optionCard(option, n, picked, onPick) {
  const input = h("input", { type: "radio", name: "option", value: String(n), checked: picked });
  input.addEventListener("change", () => onPick(n));
  return h("label", { className: "option" },
    h("span", { className: "option-pick" }, input, option.label),
    h("strong", {}, option.title),
    option.map,
    option.lines.map((text) => h("span", { className: "option-line" }, text)));
}

/** options: [{ label, title, lines, map }]. approve is the one main button; links are quieter. */
export function decideScreen({ question, lead, notes, options, picked, onPick, approve, links }) {
  return h("div", { className: "decide" },
    h("header", {}, h("h2", {}, question), [lead, ...notes].filter(Boolean).map((text) => h("p", {}, text))),
    h("div", { className: "options", role: "radiogroup", ariaLabel: question }, options.map((o, n) => optionCard(o, n, n === picked, onPick))),
    h("footer", {}, approve, links));
}
