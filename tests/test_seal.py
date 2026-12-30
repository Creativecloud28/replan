"""Seals on saved versions: an edit to the record must show, at the right version.

Uses SQLite, or PostgreSQL if TEST_DATABASE_URL points at a database made for testing.
"""

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from replan.models import Situation
from replan.practice import practice_llm
from replan.sample import load_timetable
from replan.seal import digest, payload
from replan.server import COOKIE, create_app
from replan.storage import open_storage
from replan.store import TimetableStore, situation_to_json, timetable_to_json

ORIGINAL = load_timetable()
# Two exams trade places. Whether it is a good timetable doesn't matter here.
FIRST, SECOND = sorted(ORIGINAL)[:2]
CHANGED = {**ORIGINAL, FIRST: ORIGINAL[SECOND], SECOND: ORIGINAL[FIRST]}
FLOOD = Situation(closed_halls=frozenset({("GREAT", "Wed-1")}))


@pytest.fixture
def storage(tmp_path):
    return open_storage(tmp_path, os.environ.get("TEST_DATABASE_URL"))


@pytest.fixture
def db(storage):
    return storage[0]


def new_store(db):
    return TimetableStore(db, ORIGINAL, uuid.uuid4().hex)


def filled(db):
    """Four versions: the original, two repairs and an undo."""
    store = new_store(db)
    store.apply("a", 1, CHANGED, FLOOD, frozenset({"no_saturday"}), "Burst pipe in the Great Hall – “shut” all day")
    store.apply("b", 2, ORIGINAL, FLOOD, frozenset(), "Q. Reyes has flu")
    store.undo(3)
    return store


def edit(store, *statements):
    """Change the database behind the app's back. Each `?` is the visitor."""
    with store._db.transaction(store._visitor) as run:
        for sql in statements:
            run(sql, (store._visitor,) * sql.count("?"))


def as_the_browser_does(records, state):
    """What web/lib/seals.js works out, from only what the server sends. Returns the first bad version, or None."""
    last = newest = None
    shown = {v["version"]: v for v in state["history"]}
    for n, v in enumerate(records, 1):
        if v["number"] != n or v["label"] is None or (v["seal"] is None and (last or shown[n]["seal"])):
            return n
        if v["seal"] is None:
            continue
        if hashlib.sha256(v["payload"].encode("utf-8")).hexdigest() != v["seal"]:
            return n
        newest = json.loads(v["payload"])
        if newest["previous"] != last:
            return max(1, n - 1)
        if [newest["number"], v["seal"], newest["at"], newest["label"]] != [n, *(shown[n][k] for k in ("seal", "at", "label"))]:
            return n
        last = v["seal"]
    if len(records) != state["version"]:
        return len(records) + 1
    if newest and (any(newest[k] != state[k] for k in ("timetable", "relaxed"))
                   or any(state["situation"][k] != kept for k, kept in newest["situation"].items())):
        return state["version"]
    return None


def page(store):
    """The parts of /api/state that the browser compares with."""
    now = store.current()
    return json.loads(json.dumps({
        "version": now.number, "history": store.history(), "timetable": timetable_to_json(now.timetable),
        "situation": situation_to_json(now.situation), "relaxed": sorted(now.relaxed)}))


# --- a record nobody touched -----------------------------------------------


def test_repairs_and_undo_are_each_sealed(db):
    before = datetime.now(timezone.utc).replace(microsecond=0)
    store = filled(db)
    records = store.records()
    assert [r["number"] for r in records] == [1, 2, 3, 4] and store.verify() is None
    assert [r["label"] for r in records][::3] == ["Original timetable", "Undid version 3"]
    sealed = [json.loads(r["payload"]) for r in records]
    assert [s["previous"] for s in sealed] == [None, *(r["seal"] for r in records[:-1])]
    assert [s["run"] for s in sealed] == ["initial", "a", "b", "undo-3"] and [s["parent"] for s in sealed] == [None, 1, 2, 1]
    assert sealed[1]["timetable"] == timetable_to_json(CHANGED) and sealed[1]["relaxed"] == ["no_saturday"]
    assert all(before <= datetime.fromisoformat(r["at"]) <= datetime.now(timezone.utc) for r in records)
    assert as_the_browser_does(records, page(store)) is None


def test_the_same_run_adds_no_second_link(db):
    store = filled(db)
    before = store.records()
    assert store.apply("a", 1, CHANGED, FLOOD, frozenset(), "Again") == 2
    assert store.records() == before


def test_a_restart_adds_nothing(db):
    store = filled(db)
    before = store.records()
    assert TimetableStore(db, ORIGINAL, store._visitor).records() == before


def test_visitors_have_separate_chains(db):
    one, two = filled(db), filled(db)
    edit(one, "UPDATE versions SET label = 'Nothing happened' WHERE visitor = ? AND number = 2")
    assert one.verify() == 2 and two.verify() is None


# --- a record somebody edited ----------------------------------------------

EDITS = {
    "timetable": (2, ["UPDATE versions SET timetable = (SELECT o.timetable FROM versions o WHERE o.visitor = ? AND o.number = 1)"
                      " WHERE visitor = ? AND number = 2"]),
    "label": (2, ["UPDATE versions SET label = 'Nothing happened' WHERE visitor = ? AND number = 2"]),
    "original": (1, ["UPDATE versions SET label = 'Something else' WHERE visitor = ? AND number = 1"]),
    "newest": (4, ["UPDATE versions SET label = 'Something else' WHERE visitor = ? AND number = 4"]),
    "closures": (3, ["UPDATE versions SET situation = '{}' WHERE visitor = ? AND number = 3"]),
    "rules bent": (2, ["UPDATE versions SET relaxed = '[]' WHERE visitor = ? AND number = 2"]),
    "damaged": (3, ["UPDATE versions SET timetable = 'not json' WHERE visitor = ? AND number = 3"]),
    "run": (3, ["UPDATE versions SET run_id = 'c' WHERE visitor = ? AND number = 3"]),
    "undo target": (4, ["UPDATE versions SET parent = 2 WHERE visitor = ? AND number = 4"]),
    "time": (3, ["UPDATE seals SET at = '2026-01-01T09:00:00+00:00' WHERE visitor = ? AND number = 3"]),
    "seal": (2, ["UPDATE seals SET seal = 'abc' WHERE visitor = ? AND number = 2"]),
    "row deleted": (2, ["DELETE FROM versions WHERE visitor = ? AND number = 2", "DELETE FROM seals WHERE visitor = ? AND number = 2"]),
    "row deleted, seal left": (4, ["DELETE FROM versions WHERE visitor = ? AND number = 4"]),
    "seal removed": (3, ["DELETE FROM seals WHERE visitor = ? AND number = 3"]),
    "first seal removed": (1, ["DELETE FROM seals WHERE visitor = ? AND number = 1"]),
    "rows swapped": (2, [f"UPDATE versions SET number = {a} WHERE visitor = ? AND number = {b}" for a, b in ((99, 2), (2, 3), (3, 99))]),
    "rows and seals swapped": (2, [f"UPDATE {table} SET number = {a} WHERE visitor = ? AND number = {b}"
                                   for table in ("versions", "seals") for a, b in ((99, 2), (2, 3), (3, 99))]),
}


@pytest.mark.parametrize("name", EDITS)
def test_an_edit_is_found_at_the_right_version(db, name):
    store = filled(db)
    seen = page(store)  # the page was open before the edit
    broken, statements = EDITS[name]
    edit(store, *statements)
    assert store.verify() == broken
    assert as_the_browser_does(store.records(), seen) == broken


def test_an_edited_version_with_a_new_seal_is_still_found(db):
    store = filled(db)
    edit(store, "UPDATE versions SET label = 'Nothing happened' WHERE visitor = ? AND number = 2")
    forged = digest(store.records()[1]["payload"])
    edit(store, f"UPDATE seals SET seal = '{forged}' WHERE visitor = ? AND number = 2")
    assert store.verify() == 2


def test_rebuilding_every_seal_is_only_caught_by_a_seal_noted_elsewhere(db):
    """The limit that the page and the README admit to."""
    store = filled(db)
    noted = store.history()[0]["seal"][:12]
    edit(store, "UPDATE versions SET label = 'Nothing happened' WHERE visitor = ? AND number = 2")
    last = None
    with db.transaction(store._visitor) as run:
        rows = run("SELECT v.number, s.at, v.run_id, v.label, v.timetable, v.situation, v.relaxed, v.parent FROM versions v JOIN seals s"
                   " ON s.visitor = v.visitor AND s.number = v.number WHERE v.visitor = ? ORDER BY v.number", (store._visitor,)).fetchall()
        for row in rows:
            seal = digest(payload(last, *row))
            run("UPDATE seals SET previous = ?, seal = ? WHERE visitor = ? AND number = ?", (last, seal, store._visitor, row[0]))
            last = seal
    assert store.verify() is None
    assert store.history()[0]["seal"][:12] != noted


def test_a_true_seal_for_something_else_does_not_pass(db):
    """A server that sends an old but genuine record can't hide what the page really shows."""
    store = filled(db)
    records, now = store.records(), page(store)
    for key, value in (("timetable", timetable_to_json(ORIGINAL)), ("relaxed", []), ("situation", situation_to_json(Situation()))):
        assert as_the_browser_does(records, {**now, key: value}) == 4
    assert as_the_browser_does(records[:3], now) == 4


def test_removing_every_seal_shows_on_a_page_that_had_them(db):
    store = filled(db)
    seen = page(store)
    edit(store, "DELETE FROM seals WHERE visitor = ?")
    assert store.verify() is None  # looks the same as a record from before sealing
    assert as_the_browser_does(store.records(), seen) == 1


# --- versions from before sealing ------------------------------------------


def old_versions(db):
    """Two versions saved the way they were before the `seals` table existed."""
    visitor = uuid.uuid4().hex
    with db.transaction("create tables") as run:
        run("CREATE TABLE IF NOT EXISTS versions ("
            "visitor TEXT NOT NULL, number INTEGER NOT NULL, run_id TEXT NOT NULL,"
            "timetable TEXT NOT NULL, situation TEXT NOT NULL, relaxed TEXT NOT NULL,"
            "parent INTEGER, label TEXT NOT NULL,"
            "PRIMARY KEY (visitor, number), UNIQUE (visitor, run_id))")
        calm = json.dumps({"closed_halls": [], "away": [], "now": 0})  # nor were there any limits then
        for row in ((1, "initial", ORIGINAL, None, "Original timetable"), (2, "old", CHANGED, 1, "An old repair")):
            number, run_id, timetable, parent, label = row
            run("INSERT INTO versions VALUES (?, ?, ?, ?, ?, '[]', ?, ?)",
                (visitor, number, run_id, json.dumps(timetable_to_json(timetable)), calm, parent, label))
    return visitor


def test_versions_from_before_sealing_are_never_called_sealed(db):
    store = TimetableStore(db, ORIGINAL, old_versions(db))
    assert store.current().timetable == CHANGED
    assert [(r["label"], r["at"], r["payload"], r["seal"]) for r in store.records()] == [
        ("Original timetable", None, None, None), ("An old repair", None, None, None)]
    assert all(v["seal"] is v["at"] is None for v in store.history())
    assert store.verify() is None


def test_sealing_starts_with_the_next_version(db):
    store = TimetableStore(db, ORIGINAL, old_versions(db))
    assert store.undo(2) == 3  # copies closures from a version that had no limits on record
    assert store.verify() is None and as_the_browser_does(store.records(), page(store)) is None
    store.apply("new", 3, CHANGED, FLOOD, frozenset())
    assert [bool(r["seal"]) for r in store.records()] == [False, False, True, True]
    assert json.loads(store.records()[2]["payload"])["previous"] is None
    assert store.verify() is None and as_the_browser_does(store.records(), page(store)) is None
    edit(store, "UPDATE versions SET label = 'Something else' WHERE visitor = ? AND number = 3")
    assert store.verify() == 3


# --- over HTTP -------------------------------------------------------------


def test_history_over_http(storage):
    db, saver = storage
    app = create_app(db, saver, practice_llm(delay=0), "practice")
    client = TestClient(app)
    assert client.get("/api/history").status_code == 400  # no visitor yet
    client.get("/api/state")
    store = TimetableStore(db, ORIGINAL, client.cookies[COOKIE])
    store.apply("a", 1, CHANGED, FLOOD, frozenset(), "Burst pipe – “shut”")
    assert client.post("/api/undo", json={"expected": 2}).json() == {"version": 3}

    records, state = client.get("/api/history").json(), client.get("/api/state").json()
    assert [(r["number"], r["label"]) for r in records] == [(1, "Original timetable"), (2, "Burst pipe – “shut”"), (3, "Undid version 2")]
    assert [(v["version"], v["at"], v["seal"]) for v in state["history"]] == [(r["number"], r["at"], r["seal"]) for r in reversed(records)]
    assert as_the_browser_does(records, state) is None

    edit(store, "UPDATE versions SET label = 'Nothing happened' WHERE visitor = ? AND number = 2")
    assert as_the_browser_does(client.get("/api/history").json(), state) == 2

    other = TestClient(app)
    other.get("/api/state")
    assert [r["number"] for r in other.get("/api/history").json()] == [1]
