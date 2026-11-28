"""Shared fixtures and the invariant checker used by the domain tests.

``InvariantCheckingService`` wraps the real service and, after EVERY call, checks the
invariants from docs/DESIGN.md §5 against a fresh snapshot. It keeps its own record of
each learner's completed courses (an oracle independent of the service), so I5
("everyone admitted was eligible at the moment of admission") is verified using data
the service does not control.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import pytest

from waitlist.application.errors import DependencyUnavailableError
from waitlist.application.service import EnrollmentService
from waitlist.domain.models import Offering, Outcome, Result, Snapshot
from waitlist.infrastructure.memory import InMemoryLearnerDirectory
from waitlist.main import build_service


def _norm(codes: Iterable[str]) -> frozenset[str]:
    return frozenset(c.strip().upper() for c in codes)


def assert_invariants(snap: Snapshot, prev: Snapshot | None = None) -> None:
    enrolled, waitlist = snap.enrolled, snap.waitlist
    assert len(enrolled) <= snap.capacity, "I1: over capacity"
    assert not set(enrolled) & set(waitlist), "I2: learner both enrolled and waitlisted"
    assert len(set(enrolled)) == len(enrolled), "I3: duplicate enrollment record"
    assert len(set(waitlist)) == len(waitlist), "I3: duplicate waitlist record"
    if waitlist:
        assert len(enrolled) == snap.capacity, "I4: idle seat while learners are waiting"
    assert snap.seats_available == snap.capacity - len(enrolled)
    if prev is not None:
        # I6: survivors keep their relative order and sit before any newcomers.
        prev_set, cur_set = set(prev.waitlist), set(waitlist)
        survivors_now = [x for x in waitlist if x in prev_set]
        survivors_before = [x for x in prev.waitlist if x in cur_set]
        assert survivors_now == survivors_before, "I6: waitlist reordered"
        assert list(waitlist[: len(survivors_now)]) == survivors_now, "I6: newcomer not at tail"


class InvariantCheckingService:
    """Test proxy: same public API as EnrollmentService, plus invariant checks."""

    def __init__(self, service: EnrollmentService) -> None:
        self.service = service
        self.completed: dict[str, frozenset[str]] = {}

    @property
    def prerequisites(self) -> frozenset[str]:
        return self.service.offering.prerequisites

    def _eligible(self, learner_id: str) -> bool:
        return self.prerequisites <= self.completed.get(learner_id, frozenset())

    def upsert_learner(self, learner_id: str, completed_courses: Iterable[str]):
        prev = self.service.snapshot()
        courses = list(completed_courses)
        record = self.service.upsert_learner(learner_id, courses)
        self.completed[learner_id] = _norm(courses)
        snap = self.service.snapshot()
        assert (snap.enrolled, snap.waitlist) == (prev.enrolled, prev.waitlist), (
            "updating a learner record must not move anyone"
        )
        return record

    def register(self, *learner_ids: str, courses: Iterable[str] = ("CS101",)) -> None:
        """Register learners with the given completed courses (eligible by default)."""
        for learner_id in learner_ids:
            self.upsert_learner(learner_id, courses)

    def enroll_all(self, *learner_ids: str) -> list[Result]:
        return [self.enroll(learner_id) for learner_id in learner_ids]

    def enroll(self, learner_id: str) -> Result:
        return self._checked(self.service.enroll, learner_id)

    def drop(self, learner_id: str) -> Result:
        return self._checked(self.service.drop, learner_id)

    def snapshot(self) -> Snapshot:
        return self.service.snapshot()

    def _checked(self, op: Callable[[str], Result], learner_id: str) -> Result:
        prev = self.service.snapshot()
        result = op(learner_id)
        snap = self.service.snapshot()
        assert_invariants(snap, prev)
        if not result.changed:
            assert snap == prev, f"{result.outcome} reported changed=False but state changed"
        admitted = [result.promoted] if result.promoted else []
        if result.outcome is Outcome.ENROLLED:
            admitted.append(learner_id)
        for learner in admitted:
            assert self._eligible(learner), f"I5: ineligible learner {learner} admitted"
        return result


ServiceFactory = Callable[..., InvariantCheckingService]


@pytest.fixture
def make_service() -> ServiceFactory:
    def factory(
        capacity: int = 2, prerequisites: Iterable[str] = ("CS101",)
    ) -> InvariantCheckingService:
        offering = Offering(
            offering_id="CS201-TEST",
            course_code="CS201",
            capacity=capacity,
            prerequisites=frozenset(prerequisites),
        )
        return InvariantCheckingService(build_service(offering))

    return factory


class FlakyLearnerDirectory(InMemoryLearnerDirectory):
    """Test double: the external records system fails for chosen learners.

    ``fail_with`` picks the failure: DependencyUnavailableError is what a well-behaved
    adapter raises; any other exception simulates an adapter bug. Learners in
    ``forgotten`` have no record (lookup returns None).
    """

    def __init__(self) -> None:
        super().__init__()
        self.unavailable_for: set[str] = set()
        self.forgotten: set[str] = set()
        self.fail_with: type[Exception] = DependencyUnavailableError

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        if learner_id in self.unavailable_for:
            raise self.fail_with(f"records system unavailable for {learner_id}")
        if learner_id in self.forgotten:
            return None
        return super().completed_courses(learner_id)


@pytest.fixture
def flaky_directory() -> FlakyLearnerDirectory:
    return FlakyLearnerDirectory()


@pytest.fixture
def check_invariants() -> Callable[..., None]:
    """Expose ``assert_invariants`` to tests without importing from conftest."""
    return assert_invariants
