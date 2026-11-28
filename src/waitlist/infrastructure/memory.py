"""In-memory adapters for the application ports (process-lifetime storage).

Concurrency (DESIGN §7):
    * isolation: one ``threading.Lock`` per roster, held for the whole transaction, so
      a check-then-act sequence (duplicate? eligible? seat free? write) can never
      interleave with another request;
    * atomicity: copy-on-write. The transaction mutates a copy that replaces the
      committed roster only if the block exits normally and passes the invariant check;
    * liveness: lock waits are bounded by a timeout instead of hanging forever;
    * lock-free reads: a committed roster is never mutated again (transactions work on
      copies, and commit is an atomic reference swap), so snapshots need no lock and
      readers never wait for writers.

Lock ordering: the learner directory's lock is only ever held briefly and never takes
the roster lock, so the two locks cannot deadlock.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from waitlist.application.errors import TransactionTimeoutError
from waitlist.domain.errors import InvariantViolationError
from waitlist.domain.models import Offering, Snapshot
from waitlist.domain.roster import Roster

logger = logging.getLogger(__name__)

#: Generous for in-memory work (microseconds); only a bug could hold the lock this long.
DEFAULT_LOCK_TIMEOUT_SECONDS: Final = 5.0


class InMemoryRosterRepository:
    """Roster storage with exclusive, atomic, invariant-checked transactions."""

    def __init__(
        self, offering: Offering, *, lock_timeout: float = DEFAULT_LOCK_TIMEOUT_SECONDS
    ) -> None:
        self._committed = Roster(offering)
        self._lock = threading.Lock()
        self._lock_timeout = lock_timeout

    @property
    def offering(self) -> Offering:
        """The offering whose roster is stored."""
        return self._committed.offering

    @contextmanager
    def transaction(self) -> Iterator[Roster]:
        """Yield a working copy of the roster; commit it only on success (see module doc).

        Raises:
            TransactionTimeoutError: if the lock is not acquired within the timeout.
            InvariantViolationError: if the working copy breaks an invariant (rolled back).
        """
        with self._locked():
            working = self._committed.copy()
            # If the caller's block raises, execution never reaches the commit below:
            # `working` is discarded and the committed roster is untouched (rollback).
            yield working
            if violations := working.invariant_violations():
                logger.error("commit_refused invariant_violations=%s", violations)
                raise InvariantViolationError("; ".join(violations))
            self._committed = working  # commit: a single reference swap

    def snapshot(self) -> Snapshot:
        """Return an immutable copy of the committed roster (lock-free, see module doc)."""
        return self._committed.snapshot()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        if not self._lock.acquire(timeout=self._lock_timeout):
            logger.warning("lock_timeout seconds=%s", self._lock_timeout)
            raise TransactionTimeoutError(
                f"offering busy: lock not acquired within {self._lock_timeout}s"
            )
        try:
            yield
        finally:
            self._lock.release()


class InMemoryLearnerDirectory:
    """Thread-safe learner records. In-memory, so it never raises DependencyUnavailable."""

    def __init__(self) -> None:
        self._records: dict[str, frozenset[str]] = {}
        self._lock = threading.Lock()

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        """Return the learner's completed course codes, or ``None`` if unknown."""
        with self._lock:
            return self._records.get(learner_id)

    def save(self, learner_id: str, completed_courses: frozenset[str]) -> None:
        """Create or replace a learner's completed courses."""
        with self._lock:
            self._records[learner_id] = frozenset(completed_courses)
