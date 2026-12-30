/** Check the seals on saved versions here in the browser. `seal.py` says what a seal is, and what it can't show. */

export const shortSeal = (seal) => seal.slice(0, 12); // short enough to write down

export const savedAt = (at) => new Date(at).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZoneName: "short" });

async function hash(text) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Equal, whatever order the keys are in. */
const same = (a, b) => a === b || (a !== null && b !== null && typeof a === "object" && typeof b === "object"
  && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every((k) => same(a[k], b[k])));

const says = (state) => (text) => ({ state, text });
const good = says("good"), bad = says("bad"), unsure = says("unsure");

/** `records` is every version as the server has it now, oldest first. `world` is what this page shows. */
export async function checkSeals(records, world) {
  if (!globalThis.crypto?.subtle) return unsure("Browsers only check seals on a secure page. Open this site with https:// at the start of its address, then try again.");
  let last = null, matched = 0, unsealed = 0, newest = null;
  for (const [i, v] of records.entries()) {
    const n = i + 1;
    if (v.number !== n || v.label === null) return bad(`Version ${n} is missing.`);
    const shown = world.history.find((x) => x.version === n);
    if (!v.seal) {
      if (last || shown?.seal) return bad(`Version ${n} has lost its seal.`);
      unsealed++;
      continue;
    }
    if (await hash(v.payload) !== v.seal) return bad(`Version ${n} was changed after it was saved.`);
    newest = JSON.parse(v.payload);
    // This one is intact, so the one before it was given a new seal, or lost its own.
    if (newest.previous !== last) return bad(last ? `Version ${n - 1} was changed after it was saved.` : `Version ${Math.max(1, n - 1)} has lost its seal.`);
    // A matching seal means little if it belongs to something other than what is on the page.
    if (newest.number !== n || (shown && (shown.seal !== v.seal || shown.at !== newest.at || shown.label !== newest.label))) return differs(n);
    last = v.seal;
    matched++;
  }
  if (records.length < world.version) return bad(`Version ${records.length + 1} is missing.`);
  if (records.length > world.version) return unsure("The timetable has changed since this page was opened. Reload the page and check again.");
  if (!matched) return unsure("No version here has a seal, so there is nothing to check. That is normal if they were saved before sealing began. The next one will be sealed.");
  // Versions from before the officer's limits existed have fewer kinds of closure on record.
  if (!same(newest.timetable, world.timetable) || !same(newest.relaxed, world.relaxed)
    || !Object.keys(newest.situation).every((k) => same(newest.situation[k], world.situation[k]))) return differs(world.version);
  const match = matched === 1 ? "The seal matches." : `All ${matched} seals match.`;
  if (!unsealed) return good(`${match} Nothing has been changed since it was saved.`);
  return good(`${match} Nothing with a seal has been changed since it was saved. ${unsealed === 1 ? "Version 1 was" : `Versions 1 to ${unsealed} were`} saved before sealing began, so ${unsealed === 1 ? "it" : "they"} can't be checked.`);
}

const differs = (n) => bad(`This page shows version ${n} differently from its sealed record. Reload the page and check again.`);
