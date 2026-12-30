/** Buttons that run an action once and show any problem. */
import { h } from "../lib/dom.js";

export function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 6000);
}

export async function act(el, action) {
  el.disabled = true;
  try { await action(); } catch (error) { toast(error.message); } finally { if (el.isConnected) el.disabled = false; }
}

function button(text, action, className) {
  const el = h("button", { type: "button", className }, text);
  el.addEventListener("click", () => act(el, action));
  return el;
}
export const mainButton = (text, action) => button(text, action, "main");
/** The quieter one beside it. */
export const link = (text, action) => button(text, action, "link");
