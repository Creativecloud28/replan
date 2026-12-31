/** A window onto a timetable too big to show whole: only the halls and days that a closure or a repair touches. */

/** Halls that hold several exams at once, or more than one week. */
export const isBig = (world) => world.dated || world.halls.some((x) => x.shared);

export const moved = (a, b) => Boolean(a && b) && (a.slot !== b.slot || a.hall !== b.hall);

/** {halls, slots} worth showing. Closed halls come first, then the largest. Before anything is known: the largest halls, from `now` on. */
export function windowOn(world, closed, after = {}, now = 0) {
  const halls = new Set(closed.map(([hall]) => hall)), slots = new Set(closed.map(([, slot]) => slot));
  const shut = new Set(halls);
  for (const [exam, to] of Object.entries(after || {})) {
    const from = world.timetable[exam];
    if (moved(from, to)) for (const at of [from, to]) { halls.add(at.hall); slots.add(at.slot); }
  }
  const largest = [...world.halls].sort((a, b) => shut.has(b.id) - shut.has(a.id) || b.capacity - a.capacity);
  const dates = new Set(world.slots.filter((s) => slots.size ? slots.has(s.id) : s.index >= now && s.index < now + 6).map((s) => s.date));
  // A few more halls than were touched, to show that the rest carry on as they were.
  const some = largest.filter((x) => halls.has(x.id)).concat(largest.filter((x) => !halls.has(x.id)).slice(0, Math.max(0, 6 - halls.size)));
  return { halls: some, slots: world.slots.filter((s) => dates.has(s.date)) };
}
