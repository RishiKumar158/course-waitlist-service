"""EnrollmentService: the application use cases for one offering.

Each use case validates input, opens ONE repository transaction, looks up learner
records, delegates the decision to the domain Roster, and returns its Result. The
service holds no state of its own and depends only on the domain and on ports.
"""

from __future__ import annotations

from collections.abc import Iterable

from waitlist.application.ports import LearnerDirectory, RosterRepository
from waitlist.domain.models import (
    LearnerRecord,
    Offering,
    Outcome,
    Result,
    Snapshot,
    Status,
    normalize_course_codes,
    validate_learner_id,
)


class EnrollmentService:
    def __init__(self, rosters: RosterRepository, learners: LearnerDirectory) -> None:
        self._rosters = rosters
        self._learners = learners

    @property
    def offering(self) -> Offering:
        return self._rosters.offering

    def upsert_learner(self, learner_id: str, completed_courses: Iterable[str]) -> LearnerRecord:
        """Create or replace a learner's completed courses.

        Never moves anyone: a waitlisted learner who becomes ineligible keeps their place
        until they reach the head of the queue (DESIGN A2).
        """
        validate_learner_id(learner_id)
        courses = normalize_course_codes(completed_courses)
        self._learners.save(learner_id, courses)
        return LearnerRecord(learner_id, tuple(sorted(courses)))

    def enroll(self, learner_id: str) -> Result:
        validate_learner_id(learner_id)
        with self._rosters.transaction() as roster:
            completed = self._learners.completed_courses(learner_id)
            if completed is None:
                return self._unknown(learner_id)
            return roster.enroll(learner_id, completed)

    def drop(self, learner_id: str) -> Result:
        validate_learner_id(learner_id)
        with self._rosters.transaction() as roster:
            if self._learners.completed_courses(learner_id) is None:
                return self._unknown(learner_id)
            return roster.drop(learner_id, self._completed_courses_of)

    def snapshot(self) -> Snapshot:
        return self._rosters.snapshot()

    def _completed_courses_of(self, learner_id: str) -> frozenset[str]:
        # Queued learners are always registered (records are never deleted); treating a
        # missing record as "no courses" makes them ineligible rather than crashing.
        return self._learners.completed_courses(learner_id) or frozenset()

    @staticmethod
    def _unknown(learner_id: str) -> Result:
        return Result(
            Outcome.UNKNOWN_LEARNER,
            learner_id,
            changed=False,
            status=Status.NONE,
            message=f"Unknown learner {learner_id}; the learner record must exist first.",
        )
