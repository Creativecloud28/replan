"""What an officer's objection means, worked out by plain code.

The intake agent only names the exam and the kind of limit. Here that becomes a list of places the
exam may not be. A limit can take choices away and nothing else, so whatever an objection says, and
whatever an agent makes of it, no rule gets looser and nothing gets approved.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from .models import Situation, Timetable, University

EVERY_EXAM = "EVERY_EXAM"
NOT_AT, ONLY_AT, NOT_IN, ONLY_IN, KEEP = RULES = ("not_at", "only_at", "not_in", "only_in", "keep")


def bar(uni: University, original: Timetable, situation: Situation, limits: Iterable[dict]) -> Situation:
    """The situation with these limits added. For EVERY_EXAM, an exam may always stay where it is."""
    slots, halls = set(situation.barred_slots), set(situation.barred_halls)
    for limit in limits:
        everyone, rule = limit["exam"] == EVERY_EXAM, limit["rule"]
        for e in original if everyone else [limit["exam"]]:
            at, where = original[e].slot, original[e].hall
            no_slots, no_halls = {
                NOT_AT: (set(limit["slots"]), set()),
                ONLY_AT: (set(uni.slots) - set(limit["slots"]), set()),
                NOT_IN: (set(), set(limit["halls"])),
                ONLY_IN: (set(), set(uni.halls) - set(limit["halls"])),
                KEEP: (set(uni.slots) - {at}, set(uni.halls) - {where}),
            }[rule]
            slots |= {(e, s) for s in no_slots if not (everyone and s == at)}
            halls |= {(e, h) for h in no_halls if not (everyone and h == where)}
    return replace(situation, barred_slots=frozenset(slots), barred_halls=frozenset(halls))
