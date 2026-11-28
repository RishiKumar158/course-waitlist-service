"""Unit-of-work guarantees (DESIGN §7): atomicity, integrity, bounded waits.

The failing-records-system double is only possible because the application layer
depends on the LearnerDirectory port rather than a concrete store.
"""

from __future__ import annotations

import threading

import pytest

from waitlist.application.errors import DependencyUnavailableError, TransactionTimeoutError
from waitlist.application.service import EnrollmentService
from waitlist.domain.errors import InvalidInputError, InvariantViolationError
from waitlist.domain.models import Offering, Outcome
from waitlist.infrastructure.memory import InMemoryLearnerDirectory, InMemoryRosterRepository

OFFERING = Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"}))


@pytest.fixture
def flaky_service(flaky_directory) -> EnrollmentService:
    """L1 holds the only seat; L2 then L3 are waitlisted."""
    service = EnrollmentService(InMemoryRosterRepository(OFFERING), flaky_directory)
    for learner_id in ("L1", "L2", "L3"):
        service.upsert_learner(learner_id, ["CS101"])
        service.enroll(learner_id)
    return service


def test_ac5_failure_during_promotion_rolls_back_the_whole_drop(flaky_service, flaky_directory):
    before = flaky_service.snapshot()
    flaky_directory.unavailable_for = {"L2"}  # fails AFTER L1 left the seat, mid-promotion

    with pytest.raises(DependencyUnavailableError):
        flaky_service.drop("L1")

    assert flaky_service.snapshot() == before  # L1 still enrolled, queue intact


def test_service_recovers_after_a_rolled_back_failure(flaky_service, flaky_directory):
    flaky_directory.unavailable_for = {"L2"}
    with pytest.raises(DependencyUnavailableError):
        flaky_service.drop("L1")
    flaky_directory.unavailable_for = set()

    result = flaky_service.drop("L1")

    assert (result.outcome, result.promoted) == (Outcome.DROPPED, "L2")
    assert flaky_service.snapshot().waitlist == ("L3",)


def test_repository_refuses_to_commit_a_roster_that_breaks_an_invariant():
    repo = InMemoryRosterRepository(OFFERING)
    before = repo.snapshot()

    with pytest.raises(InvariantViolationError, match="I1"), repo.transaction() as roster:
        # Simulate a bug that overbooks the course (bypasses the Roster's own rules).
        roster._enrolled.update({"L1": None, "L2": None})

    assert repo.snapshot() == before


def test_transaction_wait_is_bounded_by_a_timeout():
    repo = InMemoryRosterRepository(OFFERING, lock_timeout=0.01)
    repo._lock.acquire()  # simulate a transaction stuck holding the lock
    try:
        with pytest.raises(TransactionTimeoutError), repo.transaction():
            pass
        assert repo.snapshot().enrolled == ()  # reads never wait for the lock
    finally:
        repo._lock.release()

    with repo.transaction():  # usable again once the lock is free
        pass


@pytest.mark.parametrize("bad_courses", [None, 5, "CS101", [None], ["CS 101"]])
def test_malformed_completed_courses_raise_invalid_input(bad_courses):
    service = EnrollmentService(InMemoryRosterRepository(OFFERING), InMemoryLearnerDirectory())

    with pytest.raises(InvalidInputError):
        service.upsert_learner("L1", bad_courses)

    assert service.enroll("L1").outcome is Outcome.UNKNOWN_LEARNER  # nothing saved


def test_rollback_after_a_partial_promotion_discards_the_recorded_removal(
    flaky_service, flaky_directory
):
    flaky_service.upsert_learner("L2", [])  # L2 (head) is now ineligible
    before = flaky_service.snapshot()
    flaky_directory.unavailable_for = {"L3"}  # L2 gets removed, THEN L3's lookup fails

    with pytest.raises(DependencyUnavailableError):
        flaky_service.drop("L1")

    after = flaky_service.snapshot()
    assert after == before
    assert after.removals == ()  # the half-done removal of L2 was rolled back too


def test_enrolled_learner_can_drop_while_records_system_is_down_for_them(
    flaky_service, flaky_directory
):
    flaky_directory.unavailable_for = {"L1"}  # dropping needs no eligibility data

    result = flaky_service.drop("L1")

    assert (result.outcome, result.promoted) == (Outcome.DROPPED, "L2")


def test_enrolled_learner_whose_record_vanished_can_still_drop(flaky_service, flaky_directory):
    flaky_directory.forgotten = {"L1"}

    assert flaky_service.drop("L1").outcome is Outcome.DROPPED


def test_unknown_learner_drop_is_still_reported_as_unknown(flaky_service):
    assert flaky_service.drop("NOBODY").outcome is Outcome.UNKNOWN_LEARNER


class _BlockingDirectory(InMemoryLearnerDirectory):
    """Records lookup for one learner blocks until released (a slow external system)."""

    def __init__(self, slow_learner: str) -> None:
        super().__init__()
        self.slow_learner = slow_learner
        self.lookup_started = threading.Event()
        self.release = threading.Event()

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        if learner_id == self.slow_learner:
            self.lookup_started.set()
            self.release.wait(timeout=5)
        return super().completed_courses(learner_id)


def test_slow_requester_lookup_does_not_hold_the_offering_lock():
    directory = _BlockingDirectory(slow_learner="SLOW")
    service = EnrollmentService(InMemoryRosterRepository(OFFERING, lock_timeout=0.2), directory)
    for learner_id in ("SLOW", "FAST"):
        service.upsert_learner(learner_id, ["CS101"])

    slow = threading.Thread(target=service.enroll, args=("SLOW",))
    slow.start()
    try:
        assert directory.lookup_started.wait(timeout=5)
        # SLOW is mid-lookup. If that held the lock, this would time out (503).
        assert service.enroll("FAST").outcome is Outcome.ENROLLED
    finally:
        directory.release.set()
        slow.join(timeout=5)

    assert service.snapshot().waitlist == ("SLOW",)
