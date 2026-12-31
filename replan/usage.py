"""Limits on paid AI use, and which runs may use it. Kept in the database, so a restart resets nothing.

A run is live (Gemini) or practice (keyword rules). It starts live while the visitor and the
site are within today's limits. It can later drop from live to practice, never the other way.
Days are UTC.
"""

from __future__ import annotations

import os
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

LOCK = "ai usage"  # one shared lock, so two runs can't both take the last place


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


@dataclass(frozen=True)
class Limits:
    runs_per_visitor: int = 15  # enough to try everything in the README's tour twice
    # Clearing cookies makes a new visitor, so addresses are counted too. Higher, because
    # a campus or office can share one address.
    runs_per_address: int = 80
    dollars_per_day: float = 2.0  # everyone together

    @classmethod
    def from_env(cls) -> Limits:
        return cls(
            int(os.environ.get("REPLAN_RUNS_PER_VISITOR", cls.runs_per_visitor)),
            int(os.environ.get("REPLAN_RUNS_PER_ADDRESS", cls.runs_per_address)),
            float(os.environ.get("REPLAN_DOLLARS_PER_DAY", cls.dollars_per_day)),
        )


class Meter:
    def __init__(self, db, limits: Limits, today: Callable[[], str] = _today) -> None:
        self._db, self.limits, self._today = db, limits, today
        # Addresses are personal data, so they are only ever held in memory.
        self._addresses: Counter[tuple[str, str]] = Counter()
        self._lock = threading.Lock()
        with db.transaction("create tables") as run:
            run("CREATE TABLE IF NOT EXISTS ai_runs (visitor TEXT NOT NULL, run_id TEXT NOT NULL, day TEXT NOT NULL,"
                " mode TEXT NOT NULL, why TEXT, PRIMARY KEY (visitor, run_id))")
            run("CREATE TABLE IF NOT EXISTS ai_spend (day TEXT PRIMARY KEY, dollars DOUBLE PRECISION NOT NULL)")

    def _spent(self, run) -> float:
        row = run("SELECT dollars FROM ai_spend WHERE day = ?", (self._today(),)).fetchone()
        return row[0] if row else 0.0

    def _used(self, run, visitor: str) -> int:
        return run("SELECT COUNT(*) FROM ai_runs WHERE visitor = ? AND day = ? AND mode = 'live'",
                   (visitor, self._today())).fetchone()[0]

    def _blocked(self, run, visitor: str, address: str) -> str | None:
        if self._spent(run) >= self.limits.dollars_per_day:
            return "budget"
        if self._used(run, visitor) >= self.limits.runs_per_visitor:
            return "visitor"
        if self._addresses[self._today(), address] >= self.limits.runs_per_address:
            return "address"
        return None

    def status(self, visitor: str, address: str) -> dict:
        """What a new run would be, for the page to show before it starts."""
        with self._lock, self._db.transaction(visitor) as run:
            why = self._blocked(run, visitor, address)
            left = max(0, self.limits.runs_per_visitor - self._used(run, visitor))
        return {"mode": "practice" if why else "live", "why": why,
                "left": 0 if why else left, "of": self.limits.runs_per_visitor}

    def claim(self, visitor: str, run_id: str, address: str) -> dict:
        """Decide a new run's mode, and count it if it is live."""
        with self._lock, self._db.transaction(LOCK) as run:
            why = self._blocked(run, visitor, address)
            mode = "practice" if why else "live"
            run("INSERT INTO ai_runs VALUES (?, ?, ?, ?, ?)", (visitor, run_id, self._today(), mode, why))
            if not why:
                today = self._today()
                for old in [k for k in self._addresses if k[0] != today]:
                    del self._addresses[old]
                self._addresses[today, address] += 1
        return {"mode": mode, "why": why}

    def saved(self, visitor: str, run_id: str) -> dict:
        with self._db.transaction(visitor) as run:
            row = run("SELECT mode, why FROM ai_runs WHERE visitor = ? AND run_id = ?", (visitor, run_id)).fetchone()
        return {"mode": row[0], "why": row[1]} if row else {"mode": "practice", "why": None}

    def carry_on(self, visitor: str, run_id: str) -> dict:
        """The mode for the next part of a run. A live run stops being live once the budget is gone."""
        now = self.saved(visitor, run_id)
        if now["mode"] == "live":
            with self._db.transaction(visitor) as run:
                spent = self._spent(run)
            if spent >= self.limits.dollars_per_day:
                return self.drop(visitor, run_id, "budget")
        return now

    def drop(self, visitor: str, run_id: str, why: str) -> dict:
        """Move a live run to practice mode. It no longer counts towards the visitor's limit."""
        with self._db.transaction(LOCK) as run:
            run("UPDATE ai_runs SET mode = 'practice', why = ? WHERE visitor = ? AND run_id = ?", (why, visitor, run_id))
        return {"mode": "practice", "why": why}

    def spend(self, dollars: float) -> None:
        with self._db.transaction(LOCK) as run:
            run("INSERT INTO ai_spend VALUES (?, ?) ON CONFLICT (day)"
                " DO UPDATE SET dollars = ai_spend.dollars + excluded.dollars", (self._today(), dollars))
