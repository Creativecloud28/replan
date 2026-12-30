"""Seals on saved versions, so that a later edit shows.

A seal is a SHA-256 hash of everything in a version, its time, and the seal before it. Change a
saved version and its seal no longer matches. Change its seal as well and the next one doesn't.

What this can't show: someone with full control of the database could rebuild every seal, or
remove the newest versions. Only a seal written down somewhere else would give that away.
"""

from __future__ import annotations

import hashlib
import json


def _parsed(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return text  # damaged, so it can't match its seal, but the other versions can still be checked


def payload(previous: str | None, number: int, at: str, run_id: str, label: str, timetable: str, situation: str,
            relaxed: str, parent: int | None) -> str:
    """The exact text a seal is made from. It is plain ASCII, so a browser hashes the same bytes."""
    return json.dumps({
        "previous": previous, "number": number, "at": at, "run": run_id, "label": label, "timetable": _parsed(timetable),
        "situation": _parsed(situation), "relaxed": _parsed(relaxed), "parent": parent,
    }, sort_keys=True, separators=(",", ":"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def first_broken(records: list[dict]) -> int | None:
    """The first version that is missing or was changed, or None. `web/lib/seals.js` does the same in the browser.

    Versions saved before sealing began have no seal. That is only believed before the first seal.
    """
    last = None
    for n, record in enumerate(records, 1):
        if record["number"] != n or record["label"] is None:
            return n
        if record["seal"] is None:
            if last:
                return n
            continue
        if digest(record["payload"]) != record["seal"]:
            return n
        if json.loads(record["payload"])["previous"] != last:
            return max(1, n - 1)  # this one is intact, so the one before it was given a new seal, or lost its own
        last = record["seal"]
    return None
