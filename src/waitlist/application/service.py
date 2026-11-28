"""EnrollmentService: the application use cases for one offering.

Each use case validates input, opens ONE repository transaction, looks up learner
records, delegates the decision to the domain Roster, logs the outcome, and returns
the Result. The service holds no state and depends only on the domain and on ports.
"""

from __future__ import annotations

import logging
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

logger = logging.getLogger(__name__)


class EnrollmentService:
    """Use cases: register learner records, enroll, drop, and read the offering state.

    Error contract for every method:
        * expected business outcomes are returned as ``Result`` (never raised);
        * ``InvalidInputError`` for malformed input (nothing changes);
        * ``ServiceUnavailableError`` subclasses for transient failures (rolled back,
          safe to retry).
    """

    def __init__(self, rosters: RosterRepository, learners: LearnerDirectory) -> None:
        self._rosters = rosters
        self._learners = learners

    @property
    def offering(self) -> Offering:
        """The offering this service manages."""
        return self._rosters.offering

    def upsert_learner(self, learner_id: str, completed_courses: Iterable[str]) -> LearnerRecord:
        """Create or replace a learner's completed courses.

        Never moves anyone: a waitlisted learner who becomes ineligible keeps their
        place until they reach the head of the queue (DESIGN A2).
        """
        validate_learner_id(learner_id)
        courses = normalize_course_codes(completed_courses)
        self._learners.save(learner_id, courses)
        # Course count only: academic records stay out of the logs (data minimisation).
        logger.info("learner_saved learner=%s course_count=%d", learner_id, len(courses))
        return LearnerRecord(learner_id, tuple(sorted(courses)))

    def enroll(self, learner_id: str) -> Result:
        """Enroll the learner, or waitlist them if the course is full."""
        validate_learner_id(learner_id)
        # Look the requester up BEFORE taking the offering lock: the records system may be
        # slow, external I/O. A record that changes in between is treated as having
        # changed just after this request.
        completed = self._learners.completed_courses(learner_id)
        if completed is None:
            result = self._unknown(learner_id)
        else:
            with self._rosters.transaction() as roster:
                result = roster.enroll(learner_id, completed)
        self._log(result)
        return result

    def drop(self, learner_id: str) -> Result:
        """Drop an enrolled learner (promoting from the waitlist) or leave the waitlist.

        Dropping needs no eligibility data for the requester, so an enrolled learner can
        always drop, even if their record is missing or the records system is down.
        Only promotion consults records (for waitlist heads, inside the transaction,
        because eligibility is judged at the moment the seat opens).
        """
        validate_learner_id(learner_id)
        with self._rosters.transaction() as roster:
            result = roster.drop(learner_id, self._completed_courses_of)
        # Nothing changed for a non-member; records only tell "unknown" (404) apart
        # from "known but not enrolled" (409).
        if (
            result.outcome is Outcome.NOT_ENROLLED
            and self._learners.completed_courses(learner_id) is None
        ):
            result = self._unknown(learner_id)
        self._log(result)
        return result

    def snapshot(self) -> Snapshot:
        """Return a consistent view of the offering's committed state."""
        return self._rosters.snapshot()

    def _completed_courses_of(self, learner_id: str) -> frozenset[str]:
        # Queued learners are always registered (records are never deleted). If one
        # were missing anyway, "no courses" makes them ineligible instead of crashing.
        return self._learners.completed_courses(learner_id) or frozenset()

    @staticmethod
    def _unknown(learner_id: str) -> Result:
        return Result(
            outcome=Outcome.UNKNOWN_LEARNER,
            learner_id=learner_id,
            changed=False,
            status=Status.NONE,
            message=f"Unknown learner {learner_id}; the learner record must exist first.",
        )

    @staticmethod
    def _log(result: Result) -> None:
        # Logged only AFTER the transaction committed, so logs never describe a change
        # that was rolled back.
        logger.info(
            "%s learner=%s changed=%s position=%s promoted=%s",
            result.outcome,
            result.learner_id,
            result.changed,
            result.waitlist_position,
            result.promoted,
        )
        for removal in result.removed_from_waitlist:
            logger.info(
                "removed_from_waitlist learner=%s reason=%s missing=%s",
                removal.learner_id,
                removal.reason,
                list(removal.missing_prerequisites),
            )
