"""EnrollmentService: the single owner of one offering's enrollment and waitlist state.

All business rules live here (docs/DESIGN.md §4). The HTTP layer only translates.

Locking discipline (DESIGN §7): every public method holds ``self._lock`` for its whole
check-then-act sequence. Private ``_helpers`` assume the lock is already held and never
acquire it, because ``threading.Lock`` is not reentrant.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable

from waitlist.models import (
    LearnerRecord,
    Offering,
    Outcome,
    RemovalReason,
    Result,
    Snapshot,
    Status,
    WaitlistRemoval,
    normalize_course_codes,
    validate_learner_id,
)


class EnrollmentService:
    def __init__(self, offering: Offering) -> None:
        self._offering = offering
        self._lock = threading.Lock()
        self._learners: dict[str, frozenset[str]] = {}
        # dicts used as ordered sets: insertion order, O(1) membership and removal.
        self._enrolled: dict[str, None] = {}
        self._waitlist: dict[str, None] = {}  # FIFO: first key is the head
        self._removals: list[WaitlistRemoval] = []

    @property
    def offering(self) -> Offering:
        return self._offering

    # ------------------------------------------------------------------ commands

    def upsert_learner(self, learner_id: str, completed_courses: Iterable[str]) -> LearnerRecord:
        """Create or replace a learner's completed courses.

        Changing a record never moves anyone: a waitlisted learner who becomes
        ineligible keeps their place until they reach the head (DESIGN A2).
        """
        validate_learner_id(learner_id)
        courses = normalize_course_codes(completed_courses)  # frozen copy
        with self._lock:
            self._learners[learner_id] = courses
        return LearnerRecord(learner_id, tuple(sorted(courses)))

    def enroll(self, learner_id: str) -> Result:
        """Enroll if a seat is free, otherwise waitlist. Check order: DESIGN §4.2."""
        validate_learner_id(learner_id)
        course = self._offering.course_code
        with self._lock:
            if learner_id not in self._learners:
                return self._unknown(learner_id)

            if learner_id in self._enrolled:
                return Result(
                    Outcome.ALREADY_ENROLLED,
                    learner_id,
                    changed=False,
                    status=Status.ENROLLED,
                    message=f"{learner_id} is already enrolled in {course}.",
                )

            if learner_id in self._waitlist:
                position = self._position(learner_id)
                missing = self._missing_prerequisites(learner_id)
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

            missing = self._missing_prerequisites(learner_id)
            if missing:
                return Result(
                    Outcome.PREREQUISITES_NOT_MET,
                    learner_id,
                    changed=False,
                    status=Status.NONE,
                    message=f"{learner_id} cannot enroll in {course}: "
                    f"missing {', '.join(missing)}.",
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

    def drop(self, learner_id: str) -> Result:
        """Drop an enrolled learner (then promote) or remove a waitlisted one. DESIGN §4.3."""
        validate_learner_id(learner_id)
        course = self._offering.course_code
        with self._lock:
            if learner_id not in self._learners:
                return self._unknown(learner_id)

            if learner_id in self._enrolled:
                del self._enrolled[learner_id]
                promoted, removed = self._promote()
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

    def snapshot(self) -> Snapshot:
        with self._lock:
            return Snapshot(
                offering_id=self._offering.offering_id,
                course_code=self._offering.course_code,
                capacity=self._offering.capacity,
                prerequisites=tuple(sorted(self._offering.prerequisites)),
                enrolled=tuple(self._enrolled),
                waitlist=tuple(self._waitlist),
                removals=tuple(self._removals),
            )

    # ----------------------------------------------- private (lock already held)

    def _promote(self) -> tuple[str | None, tuple[WaitlistRemoval, ...]]:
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
            missing = self._missing_prerequisites(head)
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

    def _missing_prerequisites(self, learner_id: str) -> tuple[str, ...]:
        return tuple(sorted(self._offering.prerequisites - self._learners[learner_id]))

    def _position(self, learner_id: str) -> int:
        """1-based waitlist position. O(n), which is fine for a single offering."""
        for index, queued in enumerate(self._waitlist, start=1):
            if queued == learner_id:
                return index
        raise AssertionError(f"{learner_id} is not on the waitlist")  # caller checked

    def _unknown(self, learner_id: str) -> Result:
        return Result(
            Outcome.UNKNOWN_LEARNER,
            learner_id,
            changed=False,
            status=Status.NONE,
            message=f"Unknown learner {learner_id}; the learner record must exist first.",
        )
