/** Decide: the options side by side, and one button to approve the picked one. */
import { h } from "../lib/dom.js";

function optionCard(option, n, picked, suggested, onPick) {
  const input = h("input", { type: "radio", name: "option", value: String(n), checked: picked });
  input.addEventListener("change", () => onPick(n));
  return h("label", { className: "option" },
    h("span", { className: "option-pick" }, input, suggested ? "Suggested" : `Option ${n + 1}`),
    h("strong", {}, option.title),
    option.lines.map((text) => h("span", { className: "option-line" }, text)));
}

/**
 * question, lead: the two lines at the top.
 * options: [{ title, lines }], suggested: which one the AI recommends, or -1.
 * approve: (n) => button. links: quieter buttons beside it.
 */
export function decideScreen({ question, lead, note, options, picked, suggested, onPick, approve, links }) {
  return h("div", { className: "decide" },
    h("header", {}, h("h2", {}, question), lead && h("p", {}, lead), note),
    h("div", { className: "options", role: "radiogroup", ariaLabel: question },
      options.map((o, n) => optionCard(o, n, n === picked, n === suggested, onPick))),
    h("footer", {}, approve, links));
}
