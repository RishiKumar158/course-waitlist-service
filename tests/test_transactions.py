"""Unit-of-work guarantees (DESIGN §7): atomicity, integrity, bounded waits.

The failing-records-system double is only possible because the application layer
depends on the LearnerDirectory port rather than a concrete store.
"""

from __future__ import annotations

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
        with pytest.raises(TransactionTimeoutError):
            repo.snapshot()
    finally:
        repo._lock.release()

    assert repo.snapshot().enrolled == ()  # usable again once the lock is free


@pytest.mark.parametrize("bad_courses", [None, 5, "CS101", [None], ["CS 101"]])
def test_malformed_completed_courses_raise_invalid_input(bad_courses):
    service = EnrollmentService(InMemoryRosterRepository(OFFERING), InMemoryLearnerDirectory())

    with pytest.raises(InvalidInputError):
        service.upsert_learner("L1", bad_courses)

    assert service.enroll("L1").outcome is Outcome.UNKNOWN_LEARNER  # nothing saved
