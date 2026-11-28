"""Concurrency (AC6, DESIGN §7): racing requests never overbook, duplicate or lose state.

All threads are released together by a ``threading.Barrier``. To make a missing lock
fail reliably (instead of by luck), ``slow_transactions`` pauses inside every domain
operation, i.e. between "copy committed state" and "commit". Without the lock, racing
transactions would then overwrite each other's changes (lost updates).
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from waitlist.api.app import create_app
from waitlist.domain.models import Offering, Outcome, Result
from waitlist.domain.roster import Roster
from waitlist.main import build_service

RACE_WINDOW_SECONDS = 0.001


@pytest.fixture
def slow_transactions(monkeypatch):
    """Widen the race window: pause after each Roster decision, before commit."""
    for name in ("enroll", "drop"):
        original = getattr(Roster, name)

        def slowed(self, *args, _original=original, **kwargs):
            result = _original(self, *args, **kwargs)
            time.sleep(RACE_WINDOW_SECONDS)
            return result

        monkeypatch.setattr(Roster, name, slowed)


def race(calls: list[Callable[[], Result]]) -> list[Result]:
    """Run every call in its own thread, all released at the same instant."""
    barrier = threading.Barrier(len(calls))

    def run(call: Callable[[], Result]) -> Result:
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def make(capacity: int, learners: list[str]):
    service = build_service(Offering("CS201-TEST", "CS201", capacity, frozenset({"CS101"})))
    for learner_id in learners:
        service.upsert_learner(learner_id, ["CS101"])
    return service


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_concurrent_enrolls_never_overbook_or_lose_requests(check_invariants):
    learners = [f"L{i}" for i in range(50)]
    service = make(capacity=5, learners=learners)

    results = race([lambda x=x: service.enroll(x) for x in learners])

    outcomes = Counter(r.outcome for r in results)
    assert outcomes == {Outcome.ENROLLED: 5, Outcome.WAITLISTED: 45}
    # Serialised: every waitlisted request saw a distinct queue length.
    assert sorted(r.waitlist_position for r in results if r.waitlist_position) == list(range(1, 46))
    snap = service.snapshot()
    check_invariants(snap)
    assert set(snap.enrolled) | set(snap.waitlist) == set(learners)  # nobody lost


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_concurrent_duplicate_enrolls_create_exactly_one_seat():
    service = make(capacity=2, learners=["L1"])

    results = race([lambda: service.enroll("L1")] * 20)

    assert Counter(r.outcome for r in results) == {
        Outcome.ENROLLED: 1,
        Outcome.ALREADY_ENROLLED: 19,
    }
    assert service.snapshot().enrolled == ("L1",)


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_concurrent_duplicate_enrolls_when_full_create_one_waitlist_entry():
    service = make(capacity=1, learners=["L1", "L2"])
    service.enroll("L1")

    results = race([lambda: service.enroll("L2")] * 20)

    assert Counter(r.outcome for r in results) == {
        Outcome.WAITLISTED: 1,
        Outcome.ALREADY_WAITLISTED: 19,
    }
    assert service.snapshot().waitlist == ("L2",)


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_concurrent_drops_of_one_learner_promote_exactly_once():
    service = make(capacity=1, learners=["L1", "L2", "L3"])
    for learner_id in ("L1", "L2", "L3"):
        service.enroll(learner_id)

    results = race([lambda: service.drop("L1")] * 20)

    assert Counter(r.outcome for r in results) == {Outcome.DROPPED: 1, Outcome.NOT_ENROLLED: 19}
    assert [r.promoted for r in results if r.promoted] == ["L2"]
    snap = service.snapshot()
    assert (snap.enrolled, snap.waitlist) == (("L2",), ("L3",))


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_mixed_concurrent_enrolls_and_drops_keep_invariants(check_invariants):
    learners = [f"L{i}" for i in range(30)]
    service = make(capacity=3, learners=learners)
    for learner_id in learners[:10]:  # 3 seated, 7 waitlisted
        service.enroll(learner_id)

    calls = [lambda x=x: service.drop(x) for x in learners[:10]]
    calls += [lambda x=x: service.enroll(x) for x in learners[10:]]
    results = race(calls)

    outcomes = Counter(r.outcome for r in results)
    # Each drop removes exactly one record (promotion only moves one), and each new
    # enroll adds exactly one, so the 20 newcomers must be exactly what remains.
    assert outcomes[Outcome.DROPPED] + outcomes[Outcome.LEFT_WAITLIST] == 10
    assert outcomes[Outcome.ENROLLED] + outcomes[Outcome.WAITLISTED] == 20
    snap = service.snapshot()
    check_invariants(snap)
    assert set(snap.enrolled) | set(snap.waitlist) == set(learners[10:])
    assert len(snap.enrolled) == 3


@pytest.mark.usefixtures("slow_transactions")
def test_ac6_concurrent_http_requests_through_the_real_threadpool(check_invariants):
    """End to end: sync endpoints run in FastAPI's threadpool, so these truly race."""
    service = make(capacity=3, learners=[f"L{i}" for i in range(30)])

    with TestClient(create_app(service)) as client:
        responses = race(
            [
                lambda x=x: client.post("/offering/enrollments", json={"learner_id": f"L{x}"})
                for x in range(30)
            ]
        )

    assert Counter(r.status_code for r in responses) == {201: 30}
    assert Counter(r.json()["outcome"] for r in responses) == {"enrolled": 3, "waitlisted": 27}
    check_invariants(service.snapshot())
