"""Domain value types, enums and input validation.

Pure Python with no framework imports. Every type is immutable (frozen dataclasses,
tuples, frozensets), so values handed out of the domain can never alter its state.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, TypeGuard

from waitlist.domain.errors import InvalidInputError

#: Shared by the domain and the HTTP layer so both validate identically.
ID_PATTERN: Final = r"^[A-Za-z0-9_-]{1,64}$"
_ID_RE: Final = re.compile(ID_PATTERN)
#: Human-readable form of ID_PATTERN. Error messages state the rule and never echo the
#: rejected value, so client input is not reflected back in responses or logs.
_ID_RULE: Final = "1-64 characters: letters, digits, '_' or '-'"


def _is_valid_id(value: object) -> TypeGuard[str]:
    # fullmatch (not match/search) so a trailing "\n" cannot sneak past the "$" anchor.
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def validate_learner_id(learner_id: object) -> str:
    """Return ``learner_id`` unchanged if well-formed.

    Learner IDs are opaque and case-sensitive, so no normalisation is applied.

    Raises:
        InvalidInputError: if the ID is not a string matching ``ID_PATTERN``.
    """
    if not _is_valid_id(learner_id):
        raise InvalidInputError(f"learner id must be {_ID_RULE}")
    return learner_id


def normalize_course_code(code: object) -> str:
    """Return the trimmed, upper-cased course code (" cs101 " -> "CS101").

    Raises:
        InvalidInputError: if the normalised code does not match ``ID_PATTERN``.
    """
    normalized = code.strip().upper() if isinstance(code, str) else code
    if not _is_valid_id(normalized):
        raise InvalidInputError(f"course code must be {_ID_RULE} (after trimming)")
    return normalized


def normalize_course_codes(codes: Iterable[str] | None) -> frozenset[str]:
    """Normalise a collection of course codes into a frozenset (duplicates collapse).

    Raises:
        InvalidInputError: if ``codes`` is not a collection, or any code is malformed.
    """
    # A bare str is iterable, but "CS101" must not become {"C", "S", "1", "0"}.
    if codes is None or isinstance(codes, str | bytes) or not isinstance(codes, Iterable):
        raise InvalidInputError("completed courses must be a list of course codes")
    return frozenset(normalize_course_code(code) for code in codes)


class Outcome(StrEnum):
    """Every possible business result of an enroll or drop request."""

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
    """Why a learner was taken off the waitlist by promotion."""

    PREREQUISITES_NOT_MET = "prerequisites_not_met"


@dataclass(frozen=True, slots=True)
class Offering:
    """The one course offering this service manages. Validated on construction.

    Raises:
        InvalidInputError: on a malformed ID or course code, capacity < 1, or a
            course listed as its own prerequisite.
    """

    offering_id: str
    course_code: str
    capacity: int
    prerequisites: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not _is_valid_id(self.offering_id):
            raise InvalidInputError(f"invalid offering id: {self.offering_id!r}")
        # bool is a subclass of int: Offering(capacity=True) must not mean capacity 1.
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
        # Frozen dataclass: object.__setattr__ is the sanctioned way to store the
        # normalised values during construction.
        object.__setattr__(self, "course_code", course_code)
        object.__setattr__(self, "prerequisites", prerequisites)


@dataclass(frozen=True, slots=True)
class WaitlistRemoval:
    """Audit record: a learner removed from the waitlist head during promotion."""

    learner_id: str
    reason: RemovalReason
    missing_prerequisites: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LearnerRecord:
    """A learner's normalised completed courses (sorted for stable output)."""

    learner_id: str
    completed_courses: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Result:
    """Outcome of an enroll or drop request.

    Keyword-only to prevent mixing up its many fields at call sites.

    Attributes:
        changed: True iff the request modified any state.
        status: the learner's state AFTER the request.
    """

    outcome: Outcome
    learner_id: str
    changed: bool
    status: Status
    message: str
    waitlist_position: int | None = None
    promoted: str | None = None
    removed_from_waitlist: tuple[WaitlistRemoval, ...] = ()
    missing_prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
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
        """Free seats right now (never negative while invariant I1 holds)."""
        return self.capacity - len(self.enrolled)
