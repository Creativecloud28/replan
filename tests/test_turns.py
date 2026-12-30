"""Busy times: repairs take turns, so nobody loses options."""

import threading
import time

from fastapi.testclient import TestClient

from replan import server, workflow
from replan.turns import Turns
from test_server import REPORT, app, client, folder, start, wait  # noqa: F401


def test_first_come_first_served_and_told_how_many_are_ahead():
    turns, order, heard, hold = Turns(), [], {n: [] for n in range(4)}, threading.Event()

    def person(n):
        with turns.take(heard[n].append):
            order.append(n)
            hold.wait(5)

    people = []
    for n in range(4):
        people.append(threading.Thread(target=person, args=(n,)))
        people[-1].start()
        while not heard[n]:
            time.sleep(0.01)
    assert [h[0] for h in heard.values()] == [0, 1, 2, 3]
    hold.set()
    for p in people:
        p.join(5)
    assert order == [0, 1, 2, 3] and all(h[-1] == 0 for h in heard.values())


def test_a_failed_repair_gives_its_place_back():
    turns = Turns()
    try:
        with turns.take():
            raise RuntimeError
    except RuntimeError:
        pass
    with turns.take():
        pass


def test_five_people_at_once_get_what_they_would_get_alone(folder, monkeypatch):  # noqa: F811
    solving, most, lock, real = 0, 0, threading.Lock(), workflow.repair

    def watched(*args, **kwargs):
        nonlocal solving, most
        with lock:
            solving += 1
            most = max(most, solving)
        try:
            return real(*args, **{**kwargs, "max_plans": 1})  # one option each keeps the test short
        finally:
            with lock:
                solving -= 1

    monkeypatch.setattr(workflow, "repair", watched)
    alone = start(client(folder), "Flooded hall")["waiting"]["options"]
    shared = app(folder)
    people = [TestClient(shared) for _ in range(5)]
    runs = []
    for page in people:
        page.get("/api/state")
        reply = page.post("/api/runs", json=REPORT["Flooded hall"])
        assert reply.status_code == 202, reply.text
        runs.append(reply.json()["id"])
    ahead = set()
    while people[-1].get(f"/api/runs/{runs[-1]}").json()["running"]:
        ahead.add(people[-1].get(f"/api/runs/{runs[-1]}").json()["ahead"])
        time.sleep(0.05)
    assert [wait(p, r)["waiting"]["options"] for p, r in zip(people, runs)] == [alone] * 5
    assert most == 1 and max(ahead) >= 2


def test_too_many_people_are_told_plainly(folder, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MAX_RUNNING", 0)
    reply = client(folder).post("/api/runs", json=REPORT["Flooded hall"])
    assert reply.status_code == 429 and "queue is full" in reply.json()["detail"]
