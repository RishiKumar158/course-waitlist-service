"""Atomicity of the unit of work (DESIGN §7): a failure mid-operation leaves no trace.

Uses a test double for the LearnerDirectory port, which is only possible because the
application layer depends on the port rather than a concrete store.
"""

from __future__ import annotations

import pytest

from waitlist.application.service import EnrollmentService
from waitlist.domain.models import Offering, Outcome
from waitlist.infrastructure.memory import InMemoryLearnerDirectory, InMemoryRosterRepository


class FlakyLearnerDirectory(InMemoryLearnerDirectory):
    """Simulates the external records system failing for specific learners."""

    def __init__(self) -> None:
        super().__init__()
        self.unavailable_for: set[str] = set()

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        if learner_id in self.unavailable_for:
            raise ConnectionError(f"records system unavailable for {learner_id}")
        return super().completed_courses(learner_id)


@pytest.fixture
def flaky() -> tuple[EnrollmentService, FlakyLearnerDirectory]:
    directory = FlakyLearnerDirectory()
    offering = Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"}))
    service = EnrollmentService(InMemoryRosterRepository(offering), directory)
    for learner_id in ("L1", "L2", "L3"):
        service.upsert_learner(learner_id, ["CS101"])
    service.enroll("L1")  # seat
    service.enroll("L2")  # waitlist head
    service.enroll("L3")
    return service, directory


def test_ac5_failure_during_promotion_rolls_back_the_whole_drop(flaky):
    service, directory = flaky
    before = service.snapshot()
    directory.unavailable_for = {"L2"}  # fails AFTER L1 left the seat, during promotion

    with pytest.raises(ConnectionError):
        service.drop("L1")

    assert service.snapshot() == before  # L1 still enrolled, queue intact


def test_service_recovers_after_a_rolled_back_failure(flaky):
    service, directory = flaky
    directory.unavailable_for = {"L2"}
    with pytest.raises(ConnectionError):
        service.drop("L1")
    directory.unavailable_for = set()

    result = service.drop("L1")

    assert (result.outcome, result.promoted) == (Outcome.DROPPED, "L2")
    assert service.snapshot().waitlist == ("L3",)
