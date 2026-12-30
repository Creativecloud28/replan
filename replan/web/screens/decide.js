/** Decide: the options side by side, and one button to approve the picked one. */
import { link } from "../components/buttons.js";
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

/** Say what is wrong instead of picking. Whatever is typed can only rule places out. */
function objectionBox({ example, limits, draft, onDraft, onObject }) {
  const text = h("input", { id: "objection", type: "text", maxLength: 500, value: draft, placeholder: example, autocomplete: "off" });
  text.addEventListener("input", () => onDraft(text.value));
  const send = link("Look again", () => onObject(text.value.trim()));
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); send.click(); } });
  return h("section", { className: "objection" },
    h("label", { htmlFor: "objection" }, "Something wrong with these? Say what."),
    h("div", {}, text, send),
    limits.length > 0 && h("p", { className: "limits" }, "Ruled out so far: ", limits.map((x) => h("span", {}, x))));
}

/** options: [{ label, title, lines, map }]. approve is the one main button; links are quieter. */
export function decideScreen({ question, lead, notes, options, picked, onPick, approve, links, objection }) {
  return h("div", { className: "decide" },
    h("header", {}, h("h2", {}, question), lead && h("p", {}, lead), notes.filter(Boolean).map((text) => h("p", { className: "note" }, text))),
    h("div", { className: "options", role: "radiogroup", ariaLabel: question }, options.map((o, n) => optionCard(o, n, n === picked, onPick))),
    h("footer", {}, approve, links),
    objection && objectionBox(objection));
}
