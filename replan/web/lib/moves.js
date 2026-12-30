/** Working out which exam goes first when several move. */
const at = ({ hall, slot }) => `${hall}|${slot}`;

/** Moves in an order where each one lands in a place that is free by then. */
export function ordered(moves, from = (m) => at(m.from), to = (m) => at(m.to)) {
  const left = [...moves], done = [];
  while (left.length) {
    const free = left.findIndex((m) => !left.some((other) => other !== m && from(other) === to(m)));
    done.push(...left.splice(Math.max(free, 0), 1));
  }
  return done;
}

/** The exam that takes the place this one leaves, if any. It had to move to make room. */
export const madeRoomFor = (moves, m) => moves.find((other) => other !== m && at(other.to) === at(m.from));
