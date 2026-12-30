"""The official timetable, kept as numbered versions. Only an approved plan is written here."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .models import Booking, Situation, Timetable
from .storage import SqliteDb


def timetable_to_json(timetable: Timetable) -> dict:
    return {
        e: {"slot": b.slot, "hall": b.hall, "invigilators": sorted(b.invigilators)}
        for e, b in sorted(timetable.items())
    }


def timetable_from_json(raw: dict) -> dict[str, Booking]:
    return {e: Booking(b["slot"], b["hall"], frozenset(b["invigilators"])) for e, b in raw.items()}


def situation_to_json(s: Situation) -> dict:
    return {"closed_halls": sorted(map(list, s.closed_halls)), "away": sorted(map(list, s.away)), "now": s.now,
            "barred_slots": sorted(map(list, s.barred_slots)), "barred_halls": sorted(map(list, s.barred_halls))}


def situation_from_json(raw: dict) -> Situation:
    pairs = lambda name: frozenset(map(tuple, raw.get(name, ())))  # older records have no limits
    return Situation(pairs("closed_halls"), pairs("away"), raw["now"], pairs("barred_slots"), pairs("barred_halls"))


@dataclass(frozen=True)
class Version:
    number: int
    timetable: dict[str, Booking]
    situation: Situation  # closures and absences still in force
    relaxed: frozenset[str]  # rules this timetable already breaks, with approval
    parent: int | None  # the version that undo returns to
    label: str


class StaleVersion(RuntimeError):
    """The timetable changed after this plan was made, so the plan can't be trusted."""


class TimetableStore:
    """One visitor's timetable. `db` is a storage.py database, or a path to a SQLite file."""

    def __init__(self, db, initial: Timetable, visitor: str = "local", relaxed: frozenset[str] = frozenset()) -> None:
        """`relaxed` names the flexible rules that `initial` already breaks."""
        self._db = SqliteDb(db) if isinstance(db, (str, Path)) else db
        self._visitor = visitor
        with self._db.transaction("create tables") as run:
            run(
                "CREATE TABLE IF NOT EXISTS versions ("
                "visitor TEXT NOT NULL, number INTEGER NOT NULL, run_id TEXT NOT NULL,"
                "timetable TEXT NOT NULL, situation TEXT NOT NULL, relaxed TEXT NOT NULL,"
                "parent INTEGER, label TEXT NOT NULL,"
                "PRIMARY KEY (visitor, number), UNIQUE (visitor, run_id))"
            )
        with self._db.transaction(visitor) as run:
            run(
                "INSERT INTO versions VALUES (?, 1, 'initial', ?, ?, ?, NULL, 'Original timetable')"
                " ON CONFLICT DO NOTHING",
                (visitor, json.dumps(timetable_to_json(initial)), json.dumps(situation_to_json(Situation())),
                 json.dumps(sorted(relaxed))),
            )

    def _latest(self, run) -> Version:
        number, timetable, situation, relaxed, parent, label = run(
            "SELECT number, timetable, situation, relaxed, parent, label FROM versions"
            " WHERE visitor = ? ORDER BY number DESC LIMIT 1", (self._visitor,)).fetchone()
        return Version(
            number,
            timetable_from_json(json.loads(timetable)),
            situation_from_json(json.loads(situation)),
            frozenset(json.loads(relaxed)),
            parent,
            label,
        )

    def current(self) -> Version:
        with self._db.transaction(self._visitor) as run:
            return self._latest(run)

    def history(self) -> list[dict]:
        """Newest first."""
        with self._db.transaction(self._visitor) as run:
            rows = run("SELECT number, label FROM versions WHERE visitor = ? ORDER BY number DESC",
                       (self._visitor,)).fetchall()
        return [{"version": number, "label": label} for number, label in rows]

    def undo(self, expected: int) -> int:
        """Bring back the version before `expected`, as a new version. History is never erased."""
        with self._db.transaction(self._visitor) as run:
            now = self._latest(run)
            if now.number != expected:
                raise StaleVersion(f"The timetable is now at version {now.number}, not {expected}")
            if now.parent is None:
                raise ValueError("There is nothing to undo")
            # Taking the older version's own parent lets undo be repeated, back to the original.
            timetable, situation, relaxed, parent = run(
                "SELECT timetable, situation, relaxed, parent FROM versions WHERE visitor = ? AND number = ?",
                (self._visitor, now.parent)).fetchone()
            run("INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self._visitor, now.number + 1, f"undo-{now.number}", timetable, situation, relaxed, parent,
                 f"Undid version {now.number}"))
            return now.number + 1

    def apply(
        self, run_id: str, based_on: int, timetable: Timetable, situation: Situation, relaxed: frozenset[str],
        label: str = "Repair",
    ) -> int:
        """Save a new version and return its number. Repeating a run_id changes nothing."""
        with self._db.transaction(self._visitor) as run:  # locked first, so two runs can't both be current
            done = run("SELECT number FROM versions WHERE visitor = ? AND run_id = ?",
                       (self._visitor, run_id)).fetchone()
            if done:
                return done[0]
            latest = self._latest(run).number
            if latest != based_on:
                raise StaleVersion(f"Plan was based on version {based_on}, but the timetable is at version {latest}")
            run("INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self._visitor, latest + 1, run_id, json.dumps(timetable_to_json(timetable)),
                 json.dumps(situation_to_json(situation)), json.dumps(sorted(relaxed)), latest, label))
            return latest + 1
