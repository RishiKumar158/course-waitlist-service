"""Domain value types, enums, validation and errors.

Pure Python with no framework imports. Everything is immutable (frozen dataclasses,
tuples, frozensets), so values handed out of the domain can never alter its state.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

#: Shared by the domain and the HTTP layer so both validate identically.
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_ID_RE = re.compile(ID_PATTERN)


class InvalidInputError(ValueError):
    """Malformed input (bad ID, course code or offering config). Never changes state."""


def validate_learner_id(learner_id: object) -> str:
    """Return ``learner_id`` unchanged if well-formed, else raise ``InvalidInputError``.

    Learner IDs are opaque and case-sensitive, so no normalisation is applied.
    """
    if not isinstance(learner_id, str) or not _ID_RE.fullmatch(learner_id):
        raise InvalidInputError(f"invalid learner id: {learner_id!r}")
    return learner_id


def normalize_course_code(code: object) -> str:
    """Trim and upper-case a course code; raise ``InvalidInputError`` if malformed."""
    if not isinstance(code, str):
        raise InvalidInputError(f"invalid course code: {code!r}")
    normalized = code.strip().upper()
    if not _ID_RE.fullmatch(normalized):
        raise InvalidInputError(f"invalid course code: {code!r}")
    return normalized


def normalize_course_codes(codes: Iterable[str]) -> frozenset[str]:
    # A bare string is iterable, but "CS101" must not become {"C", "S", "1", "0"}.
    if isinstance(codes, str):
        raise InvalidInputError("expected a collection of course codes, not a single string")
    return frozenset(normalize_course_code(code) for code in codes)


class Outcome(StrEnum):
    ENROLLED = "enrolled"
    WAITLISTED = "waitlisted"
    ALREADY_ENROLLED = "already_enrolled"
    ALREADY_WAITLISTED = "already_waitlisted"
    PREREQUISITES_NOT_MET = "prerequisites_not_met"
    UNKNOWN_LEARNER = "unknown_learner"
    DROPPED = "dropped"
    LEFT_WAITLIST = "left_waitlist"
    NOT_ENROLLED = "not_enrolled"


class Status(StrEnum):
    """A learner's state in the offering after a request."""

    ENROLLED = "enrolled"
    WAITLISTED = "waitlisted"
    NONE = "none"


class RemovalReason(StrEnum):
    PREREQUISITES_NOT_MET = "prerequisites_not_met"


@dataclass(frozen=True, slots=True)
class Offering:
    offering_id: str
    course_code: str
    capacity: int
    prerequisites: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.offering_id, str) or not _ID_RE.fullmatch(self.offering_id):
            raise InvalidInputError(f"invalid offering id: {self.offering_id!r}")
        # bool is a subclass of int; Offering(capacity=True) must not mean capacity 1.
        if (
            isinstance(self.capacity, bool)
            or not isinstance(self.capacity, int)
            or self.capacity < 1
        ):
            raise InvalidInputError(f"capacity must be an integer >= 1, got {self.capacity!r}")
        course_code = normalize_course_code(self.course_code)
        prerequisites = normalize_course_codes(self.prerequisites)
        if course_code in prerequisites:
            raise InvalidInputError(f"{course_code} cannot be its own prerequisite")
        object.__setattr__(self, "course_code", course_code)
        object.__setattr__(self, "prerequisites", prerequisites)


@dataclass(frozen=True, slots=True)
class WaitlistRemoval:
    learner_id: str
    reason: RemovalReason
    missing_prerequisites: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LearnerRecord:
    learner_id: str
    completed_courses: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Result:
    """Outcome of an enroll or drop request. ``changed`` is True iff state was modified."""

    outcome: Outcome
    learner_id: str
    changed: bool
    status: Status
    message: str
    waitlist_position: int | None = None
    promoted: str | None = None
    removed_from_waitlist: tuple[WaitlistRemoval, ...] = ()
    missing_prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Snapshot:
    """A consistent, immutable copy of the offering's state at one instant."""

    offering_id: str
    course_code: str
    capacity: int
    prerequisites: tuple[str, ...]
    enrolled: tuple[str, ...]
    waitlist: tuple[str, ...]
    removals: tuple[WaitlistRemoval, ...]

    @property
    def seats_available(self) -> int:
        return self.capacity - len(self.enrolled)
