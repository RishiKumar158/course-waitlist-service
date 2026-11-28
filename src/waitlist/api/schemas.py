"""HTTP request/response models (DTOs).

Deliberately separate from the domain types: the wire format can evolve without
touching the domain, and vice versa.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from waitlist.domain.models import (
    ID_PATTERN,
    Outcome,
    Result,
    Snapshot,
    Status,
    WaitlistRemoval,
    normalize_course_code,
)

#: Upper bound on courses per learner record, to keep request bodies small.
MAX_COMPLETED_COURSES: Final = 100
#: Raw input bound, checked before normalisation.
MAX_COURSE_CODE_INPUT_LENGTH: Final = 80

LearnerId = Annotated[str, Field(pattern=ID_PATTERN, examples=["L1"])]
# Reuses the domain's normaliser: its InvalidInputError (a ValueError) becomes a 422
# whose location names the exact list item, e.g. body.completed_courses.3.
CourseCodeInput = Annotated[
    str,
    Field(max_length=MAX_COURSE_CODE_INPUT_LENGTH),
    AfterValidator(normalize_course_code),
]


class ErrorOutcome(StrEnum):
    """Outcomes produced by the HTTP layer itself (never by the domain)."""

    INVALID_REQUEST = "invalid_request"  # 422
    NOT_FOUND = "not_found"  # 404: no such route
    METHOD_NOT_ALLOWED = "method_not_allowed"  # 405
    HTTP_ERROR = "http_error"  # any other framework-level HTTP error
    SERVICE_UNAVAILABLE = "service_unavailable"  # 503: transient, retry
    INTERNAL_ERROR = "internal_error"  # 500: a bug


class _Request(BaseModel):
    # Reject unknown fields: a typo like {"learnerId": ...} must fail loudly.
    model_config = ConfigDict(extra="forbid")


class EnrollmentRequest(_Request):
    """Body of ``POST /offering/enrollments``."""

    learner_id: LearnerId


class LearnerRecordRequest(_Request):
    """Body of ``PUT /learners/{learner_id}``."""

    completed_courses: list[CourseCodeInput] = Field(
        max_length=MAX_COMPLETED_COURSES, examples=[["CS101"]]
    )


class LearnerRecordBody(BaseModel):
    """A learner's stored, normalised record."""

    learner_id: str
    completed_courses: list[str]


class WaitlistRemovalBody(BaseModel):
    """A learner removed from the waitlist head because they were ineligible."""

    learner_id: str
    reason: str
    missing_prerequisites: list[str]

    @classmethod
    def from_domain(cls, removal: WaitlistRemoval) -> WaitlistRemovalBody:
        """Convert a domain ``WaitlistRemoval``."""
        return cls(
            learner_id=removal.learner_id,
            reason=removal.reason,
            missing_prerequisites=list(removal.missing_prerequisites),
        )


class ErrorDetail(BaseModel):
    """One validation problem: where it is and what is wrong."""

    location: str
    message: str


class ResultBody(BaseModel):
    """The single response shape for enrollment operations AND every error response.

    ``changed`` is ``None`` only for ``internal_error``, where it cannot be known.
    """

    outcome: Outcome | ErrorOutcome
    changed: bool | None
    learner_id: str | None
    status: Status | None
    waitlist_position: int | None = None
    promoted: str | None = None
    removed_from_waitlist: list[WaitlistRemovalBody] = []
    missing_prerequisites: list[str] = []
    message: str
    errors: list[ErrorDetail] = []

    @classmethod
    def from_result(cls, result: Result) -> ResultBody:
        """Convert a domain ``Result``."""
        return cls(
            outcome=result.outcome,
            changed=result.changed,
            learner_id=result.learner_id,
            status=result.status,
            waitlist_position=result.waitlist_position,
            promoted=result.promoted,
            removed_from_waitlist=[
                WaitlistRemovalBody.from_domain(r) for r in result.removed_from_waitlist
            ],
            missing_prerequisites=list(result.missing_prerequisites),
            message=result.message,
        )

    @classmethod
    def error(
        cls,
        outcome: ErrorOutcome,
        message: str,
        *,
        changed: bool | None = False,
        errors: list[ErrorDetail] | None = None,
    ) -> ResultBody:
        """Build an error body (no learner context is known at this level)."""
        return cls(
            outcome=outcome,
            changed=changed,
            learner_id=None,
            status=None,
            message=message,
            errors=errors or [],
        )


class OfferingBody(BaseModel):
    """Snapshot of the offering: seats, ordered waitlist, and removal audit."""

    offering_id: str
    course_code: str
    capacity: int
    prerequisites: list[str]
    enrolled: list[str]
    waitlist: list[str]
    seats_available: int
    removals: list[WaitlistRemovalBody]

    @classmethod
    def from_snapshot(cls, snap: Snapshot) -> OfferingBody:
        """Convert a domain ``Snapshot``."""
        return cls(
            offering_id=snap.offering_id,
            course_code=snap.course_code,
            capacity=snap.capacity,
            prerequisites=list(snap.prerequisites),
            enrolled=list(snap.enrolled),
            waitlist=list(snap.waitlist),
            seats_available=snap.seats_available,
            removals=[WaitlistRemovalBody.from_domain(r) for r in snap.removals],
        )
