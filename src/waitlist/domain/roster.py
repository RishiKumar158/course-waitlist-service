"""Roster: the pure domain aggregate for one offering's seats and waitlist.

All enrollment, drop and promotion rules live here (docs/DESIGN.md §4). The Roster does
no I/O and knows nothing about locks, storage or HTTP:

* eligibility data is passed in by the caller (a learner's completed courses, or a
  lookup function for waitlist heads during promotion);
* atomicity and isolation are the repository's job (application/ports.py), which runs
  each operation against a private working copy obtained via ``copy()``.

The Roster assumes the learner exists; the application layer rejects unknown learners.
"""

from __future__ import annotations

from collections.abc import Callable

from waitlist.domain.models import (
    Offering,
    Outcome,
    RemovalReason,
    Result,
    Snapshot,
    Status,
    WaitlistRemoval,
)

#: Returns the completed courses of a learner (used for waitlist heads at promotion).
CompletedCoursesLookup = Callable[[str], frozenset[str]]


class Roster:
    def __init__(self, offering: Offering) -> None:
        self._offering = offering
        # dicts used as ordered sets: insertion order, O(1) membership and removal.
        self._enrolled: dict[str, None] = {}
        self._waitlist: dict[str, None] = {}  # FIFO: first key is the head
        self._removals: list[WaitlistRemoval] = []

    @property
    def offering(self) -> Offering:
        return self._offering

    def copy(self) -> Roster:
        """Independent working copy (for copy-on-write transactions)."""
        clone = Roster(self._offering)
        clone._enrolled = dict(self._enrolled)
        clone._waitlist = dict(self._waitlist)
        clone._removals = list(self._removals)
        return clone

    # ------------------------------------------------------------------ commands

    def enroll(self, learner_id: str, completed_courses: frozenset[str]) -> Result:
        """Enroll if a seat is free, otherwise waitlist. Check order: DESIGN §4.2 (rows 2-6)."""
        course = self._offering.course_code

        if learner_id in self._enrolled:
            return Result(
                Outcome.ALREADY_ENROLLED,
                learner_id,
                changed=False,
                status=Status.ENROLLED,
                message=f"{learner_id} is already enrolled in {course}.",
            )

        missing = self.missing_prerequisites(completed_courses)

        if learner_id in self._waitlist:
            position = self._position(learner_id)
            message = f"{learner_id} is already waitlisted for {course} at position {position}."
            if missing:
                message += (
                    f" Warning: missing {', '.join(missing)}; they will be removed from the "
                    "waitlist if still ineligible when they reach the front."
                )
            return Result(
                Outcome.ALREADY_WAITLISTED,
                learner_id,
                changed=False,
                status=Status.WAITLISTED,
                message=message,
                waitlist_position=position,
                missing_prerequisites=missing,
            )

        if missing:
            return Result(
                Outcome.PREREQUISITES_NOT_MET,
                learner_id,
                changed=False,
                status=Status.NONE,
                message=f"{learner_id} cannot enroll in {course}: missing {', '.join(missing)}.",
                missing_prerequisites=missing,
            )

        if self._has_free_seat():
            self._enrolled[learner_id] = None
            return Result(
                Outcome.ENROLLED,
                learner_id,
                changed=True,
                status=Status.ENROLLED,
                message=f"{learner_id} enrolled in {course}.",
            )

        self._waitlist[learner_id] = None
        position = len(self._waitlist)
        return Result(
            Outcome.WAITLISTED,
            learner_id,
            changed=True,
            status=Status.WAITLISTED,
            message=f"{course} is full; {learner_id} waitlisted at position {position}.",
            waitlist_position=position,
        )

    def drop(self, learner_id: str, completed_courses_of: CompletedCoursesLookup) -> Result:
        """Drop an enrolled learner (then promote) or remove a waitlisted one. DESIGN §4.3."""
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
                Outcome.DROPPED,
                learner_id,
                changed=True,
                status=Status.NONE,
                message=" ".join(parts),
                promoted=promoted,
                removed_from_waitlist=removed,
            )

        if learner_id in self._waitlist:
            del self._waitlist[learner_id]
            return Result(
                Outcome.LEFT_WAITLIST,
                learner_id,
                changed=True,
                status=Status.NONE,
                message=f"{learner_id} left the {course} waitlist; no seat opened.",
            )

        return Result(
            Outcome.NOT_ENROLLED,
            learner_id,
            changed=False,
            status=Status.NONE,
            message=f"{learner_id} is not enrolled in or waitlisted for {course}.",
        )

    # ------------------------------------------------------------------- queries

    def missing_prerequisites(self, completed_courses: frozenset[str]) -> tuple[str, ...]:
        return tuple(sorted(self._offering.prerequisites - completed_courses))

    def snapshot(self) -> Snapshot:
        return Snapshot(
            offering_id=self._offering.offering_id,
            course_code=self._offering.course_code,
            capacity=self._offering.capacity,
            prerequisites=tuple(sorted(self._offering.prerequisites)),
            enrolled=tuple(self._enrolled),
            waitlist=tuple(self._waitlist),
            removals=tuple(self._removals),
        )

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
            head = next(iter(self._waitlist))
            del self._waitlist[head]
            missing = self.missing_prerequisites(completed_courses_of(head))
            if missing:
                removal = WaitlistRemoval(head, RemovalReason.PREREQUISITES_NOT_MET, missing)
                self._removals.append(removal)
                removed.append(removal)
                continue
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
        raise AssertionError(f"{learner_id} is not on the waitlist")  # caller checked
