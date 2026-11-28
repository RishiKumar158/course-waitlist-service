"""Roster: the pure domain aggregate for one offering's seats and waitlist.

All enrollment, drop and promotion rules live here (docs/DESIGN.md §4). The Roster
does no I/O and knows nothing about locks, storage or HTTP:

* eligibility data is passed in by the caller (a learner's completed courses, or a
  lookup function used for waitlist heads during promotion);
* atomicity and isolation belong to the repository (application/ports.py), which runs
  each operation against a private working copy obtained via ``copy()``.

The Roster assumes the learner exists; the application layer rejects unknown learners.
"""

from __future__ import annotations

from collections.abc import Callable

from waitlist.domain.errors import InvariantViolationError
from waitlist.domain.models import (
    Offering,
    Outcome,
    RemovalReason,
    Result,
    Snapshot,
    Status,
    WaitlistRemoval,
)

#: Returns a learner's completed courses (used for waitlist heads at promotion).
CompletedCoursesLookup = Callable[[str], frozenset[str]]


class Roster:
    """Seats and FIFO waitlist for one offering, plus the rules that govern them."""

    def __init__(self, offering: Offering) -> None:
        self._offering = offering
        # Python dicts keep insertion order, so dict[str, None] works as an ordered set:
        # O(1) membership and O(1) removal from ANY position (needed when a learner
        # leaves the middle of the waitlist), which a list or deque cannot offer.
        self._enrolled: dict[str, None] = {}
        self._waitlist: dict[str, None] = {}  # first key = head of the queue
        self._removals: list[WaitlistRemoval] = []

    @property
    def offering(self) -> Offering:
        """The offering this roster belongs to."""
        return self._offering

    def copy(self) -> Roster:
        """Return an independent working copy (used for copy-on-write transactions)."""
        clone = Roster(self._offering)
        clone._enrolled = dict(self._enrolled)
        clone._waitlist = dict(self._waitlist)
        clone._removals = list(self._removals)
        return clone

    # ------------------------------------------------------------------ commands

    def enroll(self, learner_id: str, completed_courses: frozenset[str]) -> Result:
        """Enroll the learner if a seat is free, otherwise add them to the waitlist.

        Checks run in a fixed order (DESIGN §4.2): duplicates are answered BEFORE the
        prerequisite check, so a repeated request always returns the learner's
        existing state and never changes it.
        """
        course = self._offering.course_code
        missing = self.missing_prerequisites(completed_courses)

        if learner_id in self._enrolled:
            return self._unchanged(
                Outcome.ALREADY_ENROLLED,
                learner_id,
                Status.ENROLLED,
                f"{learner_id} is already enrolled in {course}.",
            )

        if learner_id in self._waitlist:
            position = self._position(learner_id)
            message = f"{learner_id} is already waitlisted for {course} at position {position}."
            if missing:
                # Eligibility is only enforced at the head of the queue (DESIGN A2),
                # so the learner stays queued, but we warn them now.
                message += (
                    f" Warning: missing {', '.join(missing)}; they will be removed from the "
                    "waitlist if still ineligible when they reach the front."
                )
            return Result(
                outcome=Outcome.ALREADY_WAITLISTED,
                learner_id=learner_id,
                changed=False,
                status=Status.WAITLISTED,
                message=message,
                waitlist_position=position,
                missing_prerequisites=missing,
            )

        if missing:
            return Result(
                outcome=Outcome.PREREQUISITES_NOT_MET,
                learner_id=learner_id,
                changed=False,
                status=Status.NONE,
                message=f"{learner_id} cannot enroll in {course}: missing {', '.join(missing)}.",
                missing_prerequisites=missing,
            )

        if self._has_free_seat():
            self._enrolled[learner_id] = None
            return Result(
                outcome=Outcome.ENROLLED,
                learner_id=learner_id,
                changed=True,
                status=Status.ENROLLED,
                message=f"{learner_id} enrolled in {course}.",
            )

        self._waitlist[learner_id] = None  # appended at the tail
        position = len(self._waitlist)
        return Result(
            outcome=Outcome.WAITLISTED,
            learner_id=learner_id,
            changed=True,
            status=Status.WAITLISTED,
            message=f"{course} is full; {learner_id} waitlisted at position {position}.",
            waitlist_position=position,
        )

    def drop(self, learner_id: str, completed_courses_of: CompletedCoursesLookup) -> Result:
        """Drop an enrolled learner (then promote) or remove a waitlisted one (DESIGN §4.3).

        Args:
            learner_id: the learner making the request.
            completed_courses_of: eligibility lookup for waitlist heads during promotion.
        """
        course = self._offering.course_code

        if learner_id in self._enrolled:
            del self._enrolled[learner_id]
            promoted, removed = self._promote(completed_courses_of)
            parts = [f"{learner_id} dropped from {course}."]
            parts += [
                f"{r.learner_id} removed from waitlist "
                f"(missing {', '.join(r.missing_prerequisites)})."
                for r in removed
            ]
            parts.append(f"{promoted} promoted." if promoted else "No one promoted.")
            return Result(
                outcome=Outcome.DROPPED,
                learner_id=learner_id,
                changed=True,
                status=Status.NONE,
                message=" ".join(parts),
                promoted=promoted,
                removed_from_waitlist=removed,
            )

        if learner_id in self._waitlist:
            # Leaving the queue frees no seat, so nobody is promoted.
            del self._waitlist[learner_id]
            return Result(
                outcome=Outcome.LEFT_WAITLIST,
                learner_id=learner_id,
                changed=True,
                status=Status.NONE,
                message=f"{learner_id} left the {course} waitlist; no seat opened.",
            )

        return self._unchanged(
            Outcome.NOT_ENROLLED,
            learner_id,
            Status.NONE,
            f"{learner_id} is not enrolled in or waitlisted for {course}.",
        )

    # ------------------------------------------------------------------- queries

    def missing_prerequisites(self, completed_courses: frozenset[str]) -> tuple[str, ...]:
        """Return the offering's prerequisites the learner lacks, sorted (empty = eligible)."""
        return tuple(sorted(self._offering.prerequisites - completed_courses))

    def snapshot(self) -> Snapshot:
        """Return an immutable copy of the current state."""
        return Snapshot(
            offering_id=self._offering.offering_id,
            course_code=self._offering.course_code,
            capacity=self._offering.capacity,
            prerequisites=tuple(sorted(self._offering.prerequisites)),
            enrolled=tuple(self._enrolled),
            waitlist=tuple(self._waitlist),
            removals=tuple(self._removals),
        )

    def invariant_violations(self) -> list[str]:
        """Return the structural invariants (DESIGN §5, I1-I4) that are broken, if any.

        Uniqueness (I3) is guaranteed by the dict keys, so only I1, I2 and I4 need
        checking. Repositories call this before committing, like a DB CHECK constraint.
        """
        violations = []
        if len(self._enrolled) > self._offering.capacity:
            violations.append("I1: enrolled exceeds capacity")
        if self._enrolled.keys() & self._waitlist.keys():
            violations.append("I2: learner both enrolled and waitlisted")
        if self._waitlist and self._has_free_seat():
            violations.append("I4: free seat while learners are waiting")
        return violations

    # ------------------------------------------------------------------- private

    def _promote(
        self, completed_courses_of: CompletedCoursesLookup
    ) -> tuple[str | None, tuple[WaitlistRemoval, ...]]:
        """Fill free seats from the waitlist head. The ONLY path from waitlist to seat.

        Policy (DESIGN A2): an ineligible head is skipped AND removed, with the removal
        recorded; it is never reconsidered unless the learner re-requests. A drop frees
        exactly one seat, so at most one learner is promoted per call.
        """
        promoted: str | None = None
        removed: list[WaitlistRemoval] = []
        while self._has_free_seat() and self._waitlist:
            head = next(iter(self._waitlist))  # oldest entry = first inserted key
            del self._waitlist[head]
            missing = self.missing_prerequisites(completed_courses_of(head))
            if missing:
                removal = WaitlistRemoval(head, RemovalReason.PREREQUISITES_NOT_MET, missing)
                self._removals.append(removal)
                removed.append(removal)
                continue  # try the next learner for the same seat
            self._enrolled[head] = None
            promoted = head
        return promoted, tuple(removed)

    def _has_free_seat(self) -> bool:
        return len(self._enrolled) < self._offering.capacity

    def _position(self, learner_id: str) -> int:
        """1-based waitlist position. O(n), which is fine for a single offering."""
        for index, queued in enumerate(self._waitlist, start=1):
            if queued == learner_id:
                return index
        raise InvariantViolationError(f"{learner_id} expected on the waitlist but not found")

    @staticmethod
    def _unchanged(outcome: Outcome, learner_id: str, status: Status, message: str) -> Result:
        """Build a Result for a request that was answered without changing state."""
        return Result(
            outcome=outcome, learner_id=learner_id, changed=False, status=status, message=message
        )
