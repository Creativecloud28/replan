/** Small helpers for building the page. */

/** Build an element. Text is always inserted as text, never as HTML. */
export function h(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "A, B and C" */
export const listed = (names) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
