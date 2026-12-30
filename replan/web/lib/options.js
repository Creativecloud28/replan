/** Turn the server's repair options into the few words that tell them apart. */
import { listed, plural } from "./dom.js";

/** "Thursday 10 June 2027 at 09:00" becomes "Thursday 09:00". The whole timetable is one week. */
const dayTime = (time) => time.replace(/^(\w+) .* at /, "$1 ");

/** Keep "Physics 1A" on one line at its number. */
const name = (exams, id) => exams[id].title.replace(/ (?=\S+$)/, "\u00a0");

const change = (option, exam) => option.changes.find((c) => c.exam === exam);

/** The biggest exam that ends up somewhere different, or the biggest that moves at all. */
function mainExam(options, exams) {
  const moved = [...new Set(options.flatMap((o) => o.changes.map((c) => c.exam)))].sort((a, b) => exams[b].students - exams[a].students);
  const place = (o, exam) => { const c = change(o, exam); return c && `${c.new_time}|${c.new_hall}`; };
  return moved.find((exam) => new Set(options.map((o) => place(o, exam))).size > 1) || moved[0];
}

function newPlace(options, exam, move) {
  const all = options.map((o) => change(o, exam)).filter(Boolean);
  const varies = (field) => new Set(all.map((c) => c[field])).size > 1;
  const hall = varies("new_hall") || move.new_time === move.old_time;
  return [(varies("new_time") || !hall) && dayTime(move.new_time), hall && move.new_hall].filter(Boolean).join(", ");
}

/** Costs worth saying. The first two are left out of an option when every option shares them. */
const newTimes = (o) => o.students_with_new_time ? `${plural(o.students_with_new_time, "student")} ${o.students_with_new_time === 1 ? "gets" : "get"} a new time` : "No student gets a new time";
const earlier = (o) => o.students_with_an_exam_moved_earlier ? `${o.students_with_an_exam_moved_earlier} of them earlier` : "none earlier";

export function planOptions(options, exams) {
  const exam = mainExam(options, exams);
  const same = (say) => new Set(options.map(say)).size === 1;
  const shared = [newTimes, earlier].filter(same);
  const places = options.map((o) => change(o, exam));
  const onlyTimes = places.every((c) => c && c.new_time !== c.old_time) && new Set(places.map((c) => c.new_time)).size === options.length;
  const own = [newTimes, earlier].filter((say) => !same(say));
  return {
    question: !exam ? "Pick a fix" : `Pick a new ${onlyTimes ? "time" : "place"} for ${name(exams, exam)}`,
    shared: shared.length && options[0].students_with_new_time ? `Whichever you pick, ${shared.map((say) => say(options[0])).join(", ")}.` : "",
    cards: options.map((o) => {
      const move = change(o, exam);
      const others = o.changes.filter((c) => c.exam !== exam).map((c) => name(exams, c.exam));
      const title = move ? newPlace(options, exam, move) : exam ? "Stays where it is" : "Only staff change";
      return {
        title,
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

export function ruleOptions(choices, exams, meaning) {
  return choices.map((c) => ({
    title: c.relax.map(meaning).join(", and "),
    lines: [
      ...c.changes.slice(0, 2).map((x) => `${name(exams, x.exam)} moves to ${x.new_time === x.old_time ? x.new_hall : dayTime(x.new_time)}`),
      `${newTimes(c)}, ${earlier(c)}`,
      !c.proven_least_disruptive && "A gentler fix may exist",
    ].filter(Boolean),
  }));
}
