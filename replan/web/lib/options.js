/** Turn the server's repair options into the few words that tell them apart. All of it is worked out from the options. */
import { listed, plural } from "./dom.js";
import { dayOf, dayTime, examName } from "./words.js";

const change = (option, exam) => option.changes.find((c) => c.exam === exam);

/** The biggest exam that ends up somewhere different, or the biggest that moves at all. */
function mainExam(options, world) {
  const moved = [...new Set(options.flatMap((o) => o.changes.map((c) => c.exam)))].sort((a, b) => world.exams[b].students - world.exams[a].students);
  const place = (o, exam) => { const c = change(o, exam); return c && `${c.new_time}|${c.new_hall}`; };
  return moved.find((exam) => new Set(options.map((o) => place(o, exam))).size > 1) || moved[0];
}

function titleOf(world, options, exam, move) {
  const all = options.map((o) => change(o, exam)).filter(Boolean);
  const varies = (field) => new Set(all.map((c) => c[field])).size > 1;
  const hall = varies("new_hall") || move.new_time === move.old_time;
  return [(varies("new_time") || !hall) && dayTime(world, move.new_time), hall && move.new_hall].filter(Boolean).join(", ");
}

/** What is true of this option and of no other. The suggested one is simply "Suggested". */
export function label(options, n, suggested, world) {
  if (n === suggested) return "Suggested";
  const o = options[n], others = options.filter((_, i) => i !== n);
  if (!others.length) return "The only choice";
  const only = (test) => test(o) && !others.some(test);
  if (only((x) => x.changes.every((c) => c.new_time === c.old_time))) return "Keeps every exam at the same time";
  if (only((x) => x.changes.every((c) => dayOf(world, c.new_time) === dayOf(world, c.old_time)))) return "Keeps every exam on the same day";
  if (only((x) => !x.students_with_an_exam_moved_earlier)) return "Moves nobody earlier";
  if (others.every((x) => o.changes.length < x.changes.length)) return "Moves the fewest exams";
  const spared = others[0].changes.map((c) => c.exam).filter((e) => !change(o, e) && others.every((x) => change(x, e)));
  if (spared.length) return `Leaves ${examName(world, spared[0])} where it is`;
  const base = options[suggested] || options[0];
  const more = o.changes.length - base.changes.length;
  if (more > 0 && base !== o) return `Moves ${more === 1 ? "one" : more} more ${more === 1 ? "exam" : "exams"}`;
  const students = o.students_with_new_time - base.students_with_new_time;
  if (students > 0) return `Moves ${plural(students, "more student")}`;
  if (!world.dated && only((x) => x.changes.some((c) => dayOf(world, c.new_time) === "Saturday" && dayOf(world, c.old_time) !== "Saturday"))) return "Uses Saturday";
  return others.every((x) => cost(x) === cost(o) && x.changes.length === o.changes.length) ? "Same cost, different place" : "Another way";
}

/** Costs worth saying. The first two are left out of an option when every option shares them. */
const get = (n) => `${plural(n, "student")} ${n === 1 ? "gets" : "get"}`;
const newTimes = (o) => o.students_with_new_time ? `${get(o.students_with_new_time)} a new time`
  : o.students_with_only_a_new_hall ? `${get(o.students_with_only_a_new_hall)} a new hall, none a new time` : "No student gets a new time";
const earlier = (o) => o.students_with_an_exam_moved_earlier ? `${o.students_with_an_exam_moved_earlier} of them earlier` : "none earlier";
export const cost = (o) => o.students_with_new_time ? `${newTimes(o)}, ${earlier(o)}` : newTimes(o);

export function planOptions(options, suggested, world) {
  const exam = mainExam(options, world);
  const same = (say) => new Set(options.map(say)).size === 1;
  const costs = options.some((o) => o.students_with_new_time) ? [newTimes, earlier] : [newTimes];
  const shared = same(newTimes) ? costs.filter(same) : []; // "earlier" only makes sense after "new times"
  const own = costs.filter((say) => !shared.includes(say));
  const places = options.map((o) => change(o, exam));
  const onlyTimes = places.every((c) => c && c.new_time !== c.old_time) && new Set(places.map((c) => c.new_time)).size === options.length;
  return {
    question: !exam ? "Pick a fix" : `Pick a new ${onlyTimes ? "time" : "place"} for ${examName(world, exam)}`,
    shared: shared.length && (options[0].students_with_new_time || options[0].students_with_only_a_new_hall) ? `Whichever you pick, ${shared.map((say) => say(options[0])).join(", ")}.` : "",
    cards: options.map((o, n) => {
      const move = change(o, exam);
      const others = o.changes.filter((c) => c.exam !== exam).map((c) => examName(world, c.exam));
      return {
        label: label(options, n, suggested, world),
        title: move ? titleOf(world, options, exam, move) : exam ? "Stays where it is" : "Only staff change",
        lines: [
          !exam && `${plural(o.exams_with_only_staff_changes, "exam")} affected`,
          others.length > 0 && `Also moves ${others.length > 3 ? plural(others.length, "other exam") : listed(others)}`,
          own.length > 0 && own.map((say) => say(o)).join(", "),
          !o.proven_least_disruptive && "A gentler fix may exist",
        ].filter(Boolean),
      };
    }),
  };
}

export function ruleOptions(choices, suggested, world) {
  return choices.map((c, n) => ({
    label: label(choices, n, suggested, world),
    title: c.relax.map((id) => world.rules[id] || id).join(", and "),
    lines: [
      ...c.changes.slice(0, 2).map((x) => `${examName(world, x.exam)} moves to ${x.new_time === x.old_time ? x.new_hall : dayTime(world, x.new_time)}`),
      cost(c),
      !c.proven_least_disruptive && "A gentler fix may exist",
    ].filter(Boolean),
  }));
}
