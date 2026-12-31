/** Plain words for what the server reports. */
import { listed, plural } from "./dom.js";

export const WORKING = {
  intake: "Reading the report", review: "Reading it a second time", assess: "Seeing who is affected", solve: "Finding new places",
  negotiate: "Testing which rule could bend", compare: "Comparing the options",
  hear: "Reading your objection", apply: "Saving the new timetable", notify: "Drafting student notices",
};

/** Why keyword rules are standing in for the AI. */
const NO_AI = {
  visitor: (ai) => `You have used today's live AI allowance (${ai.of} a day). It comes back at midnight UTC.`,
  address: () => "Your network has used today's live AI runs. They come back at midnight UTC.",
  budget: () => "This site has used today's AI budget. Live AI comes back at midnight UTC.",
  outage: (ai, world) => `${world.provider || "The AI"} could not be reached.`,
};

/** Said on the main screen whenever live AI was expected but isn't answering. */
export function whyNoAi(world, run) {
  const ai = run?.ai || world.ai;
  return ai.mode !== "live" && NO_AI[ai.why] ? `${NO_AI[ai.why](world.ai, world)} ${run ? "This run uses" : "Runs use"} simple rules instead, with no AI.` : "";
}

/** Live only counts as live while a provider answers: a new run still tries, but the page must not promise it. */
export const modeOf = (world, run) => run?.ai ? run.ai.mode : world.ai.mode === "live" && world.ai_down ? "down" : world.ai.mode;
export const modeName = (world, run) => ({ live: "Live AI", down: "AI not answering" })[modeOf(world, run)] || "Practice mode, no AI";

/** One line for the home page about who will answer. */
export function aiStatus(world) {
  const mode = modeOf(world, null);
  if (mode === "live") return { tone: "live", text: `Live AI: ${world.provider} ${world.models[0] || ""}. No sign-up.` };
  if (mode === "down") return { tone: "down", text: `${world.provider} isn't answering right now. If it still doesn't, your run finishes on keyword rules and says so.` };
  const why = whyNoAi(world, null); // live AI is on, but not for this visitor any more today
  if (why) return { tone: "practice", text: why };
  return { tone: "practice", text: "This site is in practice mode: keyword rules stand in for the AI agents. Everything else is real." };
}

/** "Thursday 10 June 2027 at 09:00" becomes "Thursday 09:00" when the timetable is one week, and "Thursday 10, 09:00" when it is longer. */
export const dayTime = (world, time) => world.dated ? time.replace(/^(\w+ \d+) .* at /, "$1, ") : time.replace(/^(\w+) .* at /, "$1 ");
export const dayOf = (world, time) => time.split(" ").slice(0, world.dated ? 3 : 1).join(" ");

/** Keep "Physics 1A" on one line at its number. */
export const examName = (world, id) => world.exams[id].title.replace(/ (?=\S+$)/, "\u00a0");

/** Where an exam goes, saying only what changes. */
export const newPlace = (world, c) => [c.new_time !== c.old_time && dayTime(world, c.new_time), c.new_hall !== c.old_hall && c.new_hall].filter(Boolean).join(", ");

/** One of the officer's limits, as the code understood it: "Physics 1A not on Fri 09:00, 12:30". */
export function limitWords(world, { exam, rule, slots, halls }) {
  const who = exam === "EVERY_EXAM" ? "Nothing else" : examName(world, exam);
  const times = () => when(world, slots, true), places = () => listed(halls.map((id) => world.halls.find((x) => x.id === id)?.name || id));
  const every = exam === "EVERY_EXAM";
  return `${every && rule.startsWith("only") ? "Other exams" : who} ${{
    not_at: () => every ? `may move to ${times()}` : `not on ${times()}`, only_at: () => `only on ${times()}`,
    not_in: () => every ? `may move to ${places()}` : `not in ${places()}`, only_in: () => `only in ${places()}`,
    keep: () => "stays where it is",
  }[rule]()}`;
}

/** Name slots the way people do: "Wed 09:00, 12:30, 16:00", or with `short` just "Wed" for a whole day. */
export function when(world, ids, short = false) {
  const days = new Map();
  for (const id of ids) {
    const s = world.slots.find((x) => x.id === id);
    if (s) days.set(s.day, [...(days.get(s.day) || []), s.start]);
  }
  const whole = (day, starts) => short && starts.length === world.slots.filter((s) => s.day === day).length;
  return [...days].map(([day, starts]) => whole(day, starts) ? day : `${day} ${starts.join(", ")}`).join("; ");
}

/** Something the reviewer agent objects to: "Great Hall on Wed isn't recorded". */
export function problemWords(world, { problem, about, slots }) {
  const hall = world.halls.find((x) => x.id === about)?.name;
  return `${hall || world.invigilators[about] || about} ${hall ? "closed" : "away"} on ${when(world, slots, true)}: ${problem === "not_recorded" ? "in the report, but not recorded" : "recorded, but not in the report"}`;
}

/** The closures and absences this run has found, before or after the options exist. */
export function found(run) {
  if (run?.waiting?.situation) return run.waiting.situation;
  const answer = run?.events.findLast((e) => e.agent === "intake" && e.event === "answer" && !e.answer.limits)?.answer;
  if (!answer || answer.question) return null;
  return {
    closed_halls: answer.closures.flatMap((c) => c.slots.map((s) => [c.hall, s])),
    away: answer.absences.flatMap((a) => a.slots.map((s) => [a.invigilator, s])),
  };
}

/** What is newly wrong, in a few words: "Great Hall closed". */
export function problem(world, situation) {
  const known = (list, [a, b]) => list.some(([x, y]) => x === a && y === b);
  const fresh = (name) => [...new Set(situation[name].filter((x) => !known(world.situation[name], x)).map(([id]) => id))];
  const halls = fresh("closed_halls").map((id) => world.halls.find((x) => x.id === id).name);
  const staff = fresh("away").map((id) => world.invigilators[id]);
  return [halls.length > 2 ? `${halls.length} halls closed` : halls.length && `${listed(halls)} closed`,
    staff.length > 2 ? `${staff.length} staff away` : staff.length && `${listed(staff)} away`].filter(Boolean).join(", ") || "Something changed";
}

/** "EEE110B" on two lines: letters, then the rest. */
export const codeParts = (code) => { const [, letters, rest] = code.match(/^(\D*)(.*)$/); return letters && rest ? [letters, rest] : [code.slice(0, 5), code.slice(5)]; };

export const examsMove = (n) => n ? `${plural(n, "exam")} ${n === 1 ? "moves" : "move"}` : "Only staff change";
