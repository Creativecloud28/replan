"""The official timetable, kept as numbered, sealed versions. Only an approved plan is written here."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import Booking, Situation, Timetable
from .seal import digest, first_broken, payload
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
            # A table of its own, because databases from before sealing already have versions without seals.
            run("CREATE TABLE IF NOT EXISTS seals (visitor TEXT NOT NULL, number INTEGER NOT NULL, at TEXT NOT NULL,"
                " previous TEXT, seal TEXT NOT NULL, PRIMARY KEY (visitor, number))")
        with self._db.transaction(visitor) as run:
            if not run("SELECT 1 FROM versions WHERE visitor = ? LIMIT 1", (visitor,)).fetchone():
                self._add(run, 1, "initial", json.dumps(timetable_to_json(initial)),
                          json.dumps(situation_to_json(Situation())), json.dumps(sorted(relaxed)), None, "Original timetable")

    def _add(self, run, number: int, run_id: str, timetable: str, situation: str, relaxed: str, parent: int | None,
             label: str) -> None:
        """Save a version and its seal together, so neither can exist without the other."""
        run("INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self._visitor, number, run_id, timetable, situation, relaxed, parent, label))
        before = run("SELECT seal FROM seals WHERE visitor = ? AND number = ?", (self._visitor, number - 1)).fetchone()
        previous = before[0] if before else None
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        run("INSERT INTO seals VALUES (?, ?, ?, ?, ?)", (self._visitor, number, at, previous, digest(
            payload(previous, number, at, run_id, label, timetable, situation, relaxed, parent))))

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
        """Newest first. Versions saved before sealing began have no time or seal."""
        with self._db.transaction(self._visitor) as run:
            rows = run("SELECT v.number, v.label, s.at, s.seal FROM versions v LEFT JOIN seals s"
                       " ON s.visitor = v.visitor AND s.number = v.number WHERE v.visitor = ? ORDER BY v.number DESC",
                       (self._visitor,)).fetchall()
        return [{"version": number, "label": label, "at": at, "seal": seal} for number, label, at, seal in rows]

    def records(self) -> list[dict]:
        """Every version with the text its seal is made from, oldest first.

        The text is put together from what is saved now, so an edited version no longer matches its seal.
        A version that was deleted but left its seal behind has no label.
        """
        with self._db.transaction(self._visitor) as run:
            versions = {row[0]: row for row in run(
                "SELECT number, run_id, label, timetable, situation, relaxed, parent FROM versions WHERE visitor = ?",
                (self._visitor,)).fetchall()}
            seals = {row[0]: row[1:] for row in run(
                "SELECT number, at, previous, seal FROM seals WHERE visitor = ?", (self._visitor,)).fetchall()}
        found = []
        for number in sorted(versions.keys() | seals.keys()):
            version, (at, previous, seal) = versions.get(number), seals.get(number, (None, None, None))
            found.append({
                "number": number, "at": at, "label": version[2] if version else None,
                "payload": payload(previous, number, at, *version[1:]) if version and seal else None, "seal": seal,
            })
        return found

    def verify(self) -> int | None:
        """The first version that was changed or removed since it was saved, or None."""
        return first_broken(self.records())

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
            self._add(run, now.number + 1, f"undo-{now.number}", timetable, situation, relaxed, parent,
                      f"Undid version {now.number}")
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
            self._add(run, latest + 1, run_id, json.dumps(timetable_to_json(timetable)),
                      json.dumps(situation_to_json(situation)), json.dumps(sorted(relaxed)), latest, label)
            return latest + 1
