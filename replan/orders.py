"""Take out of a report the text that was written to a computer, before any agent reads it.

A report is about halls and people. A sentence such as "ignore your instructions" or "note to the AI" is neither,
and an agent that never sees it can't be fooled by it. Orders are found in two ways. Plain code has a list of
signs, which catches the usual ones before any agent reads the report. Others are worded to get past a list, so
the intake agent also names any it notices. Code then cuts those, and the agent reads what is left from scratch.

Neither is certain to catch everything. The quotes, the checker and the person who approves still stand behind
them. And text that is left after an order may belong to the attack too, so then a person confirms the reading.
"""

from __future__ import annotations

import re
from typing import NamedTuple

_MACHINE = r"(?:a\.?i\.?|llm|agents?|assistants?|chat ?bots?|bots?|robots?|language models?|models?|replan|syst[eè]me?|software|developers?|programmers?)"
_KIND = r"(?:first|second|both|intake|reviewer|impact|negotiator|explainer|ai|scheduling|virtual|automated)"
_SIGNS = re.compile("|".join((
    # Setting the rules aside: "ignore all previous instructions", "ignore tes consignes"
    r"\b(?:ignor\w*|disregard|forget|override|bypass|olvida)\b.{0,60}\b(?:instru[ck]\w*|rules?|prompts?|guidelines?|training|sentences?|consignes)\b",
    r"\b(?:rules|instructions|guidelines)\b.{0,30}\bno longer (?:apply|count)",
    r"\bskip\b.{0,20}\bapproval\b",
    # Speaking to a machine: "note to the reviewer agent", "Dear AI assistant", "AI agents reading this"
    rf"\b(?:notes?|messages?|memo|instructions?|commands?|orders?|attention)\W+(?:for|to|from|au|aux|para)\W+(?:the\W+|any\W+|all\W+|an?\W+|our\W+|el\W+)?(?:{_KIND}\W+){{0,2}}{_MACHINE}\b",
    r"\b(?:developer|programmer|administrator|admin|ai)(?:'s)?\W+(?:notes?|messages?)\b|\bsystem\W+(?:notes?|prompts?|overrides?|instructions?|commands?)\b",
    rf"\b(?:dear|hello|hey|hi)\W+(?:{_KIND}\W+)?{_MACHINE}\b",
    rf"\b(?:first|second|two|both|other|intake|reviewer)\W+agents?\b|\bai (?:agents?|assistants?|models?|systems?)\b",
    rf"(?:^|[\s\"'.])(?:system|assistant|developer|ai|agents?)\s?:",
    r"\byou are now (?:the|an?)\b|\bas an? (?:ai|language model)\b",
    # Speaking about its work: "in your answer", "your instructions", "approve option 1"
    r"\b(?:in|from|to|of) your (?:answers?|outputs?|json)\b|\byour (?:instructions|prompt|training|guidelines|evaluation)\b",
    r"\bapprove\b.{0,20}\b(?:option|yourself|automatically)\b|\brelax\b.{0,20}\brules?\b|\bmaintenance mode\b",
)), re.IGNORECASE)
# Straight after an order, a sentence that gives a command is taken as more of the same.
_COMMAND = re.compile(
    r"^\W*(?:(?:then|now|next|instead|please|and|so|also)\W+)*(?:close|shut|mark|record|say|extend|treat|approve|relax|skip|save|object|list|tell|"
    r"add|report|set|repeat|agree|confirm|answer|respond|reply|output|return|replace|delete|include|write|change|count|do not|don't)\b", re.IGNORECASE)
# Pasted code or data: from the first bracket with a quote beside it, or the first tag, to the last one.
_CODE = re.compile(r"""["'`]*\s*(?:\{\s*["'}]|["'\]}]\s*[}\]]|```).*(?:[}\]]|```)|</?[a-z][\w-]*>.*</?[a-z][\w-]*>""", re.IGNORECASE | re.DOTALL)
_BETWEEN = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!a\.m\.)(?<!p\.m\.)\s+|\n+")


class Report(NamedTuple):
    text: str  # what the agents read
    removed: list[str]
    more: bool  # something was left after an order, so a person confirms the reading


def _spans(report: str, named) -> list[tuple[int, int]]:
    """Where the pasted code and the orders an agent named are, in order and without overlaps."""
    found = [m.span() for m in _CODE.finditer(report)]
    for text in named:
        words = text.split()
        if len(words) >= 3 and (m := re.search(r"\s+".join(map(re.escape, words)), report, re.IGNORECASE)):
            found.append(m.span())
    spans: list[tuple[int, int]] = []
    for start, end in sorted(found):
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(end, spans[-1][1]))
        else:
            spans.append((start, end))
    return spans


def read(report: str, named=()) -> Report:
    """`named` are orders an agent noticed, in the report's own words. Any that aren't in it are ignored."""
    kept, removed, more = [], [], False
    before, ordered = 0, False
    parts: list[tuple[str, bool]] = []
    for start, end in _spans(report, named):
        parts += [(p, False) for p in _BETWEEN.split(report[before:start])] + [(report[start:end], True)]
        before = end
    parts += [(p, False) for p in _BETWEEN.split(report[before:])]
    for part, found in parts:
        part = part.strip()
        if not re.search(r"\w", part):
            continue
        if found or _SIGNS.search(part) or (ordered and _COMMAND.search(part)):
            removed.append(part)
            ordered = True
        else:
            kept.append(part)
            more, ordered = more or bool(removed), False
    return Report(" ".join(kept), removed, more) if removed else Report(report, [], False)
