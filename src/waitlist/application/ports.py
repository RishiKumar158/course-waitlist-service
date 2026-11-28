"""Ports: the interfaces the application layer needs from the outside world.

Adapters live in ``waitlist.infrastructure`` (in-memory today). A database-backed
adapter would implement the same contracts, e.g. ``transaction()`` as a DB transaction
that locks the offering row (``SELECT ... FOR UPDATE``) and commits or rolls back.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from waitlist.domain.models import Offering, Snapshot
from waitlist.domain.roster import Roster


class RosterRepository(Protocol):
    """Storage for one offering's Roster, with transactional access."""

    @property
    def offering(self) -> Offering: ...

    def transaction(self) -> AbstractContextManager[Roster]:
        """Exclusive, atomic unit of work.

        Yields a Roster the caller may mutate. Contract:
        * isolation: no other transaction runs concurrently on this offering;
        * atomicity: changes are committed only if the block exits normally, and are
          discarded entirely if it raises.
        """
        ...

    def snapshot(self) -> Snapshot:
        """A consistent, committed view of the roster."""
        ...


class LearnerDirectory(Protocol):
    """Learner academic records: stand-in for an external records system."""

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        """Completed course codes, or ``None`` if the learner is unknown."""
        ...

    def save(self, learner_id: str, completed_courses: frozenset[str]) -> None: ...
