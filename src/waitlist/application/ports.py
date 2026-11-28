"""Ports: the interfaces the application layer needs from the outside world.

Adapters live in ``waitlist.infrastructure`` (in-memory today). A database adapter
would implement the same contracts, e.g. ``transaction()`` as a DB transaction that
locks the offering row (``SELECT ... FOR UPDATE``) and commits or rolls back.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from waitlist.domain.models import Offering, Snapshot
from waitlist.domain.roster import Roster


class RosterRepository(Protocol):
    """Storage for one offering's Roster, with transactional access."""

    @property
    def offering(self) -> Offering:
        """The offering whose roster is stored."""
        ...

    def transaction(self) -> AbstractContextManager[Roster]:
        """Open an exclusive, atomic unit of work and yield a Roster to mutate.

        Contract:
            * isolation: no other transaction runs concurrently on this offering;
            * atomicity: changes are committed only if the block exits normally, and
              discarded entirely if it raises;
            * integrity: a roster that breaks an invariant is never committed.

        Raises:
            TransactionTimeoutError: if exclusive access cannot be obtained in time.
            InvariantViolationError: on commit of a roster that breaks an invariant
                (the transaction is rolled back).
        """
        ...

    def snapshot(self) -> Snapshot:
        """Return a consistent view of the last committed roster.

        Raises:
            TransactionTimeoutError: if a consistent read cannot be obtained in time.
        """
        ...


class LearnerDirectory(Protocol):
    """Learner academic records: stand-in for an external records system."""

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        """Return the learner's completed course codes, or ``None`` if unknown.

        Raises:
            DependencyUnavailableError: if the records system cannot be reached.
        """
        ...

    def save(self, learner_id: str, completed_courses: frozenset[str]) -> None:
        """Create or replace a learner's completed courses.

        Raises:
            DependencyUnavailableError: if the records system cannot be reached.
        """
        ...
