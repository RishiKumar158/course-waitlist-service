"""In-memory adapters for the application ports (process-lifetime storage).

Concurrency (DESIGN §7): one ``threading.Lock`` per roster makes every transaction
exclusive, so a check-then-act sequence (duplicate? eligible? seat free? write) can
never interleave with another request. Copy-on-write gives atomicity: the transaction
works on a copy that replaces the committed roster only if the block exits normally.

Lock ordering: the learner directory's lock is only ever taken briefly, inside or
outside a roster transaction, and never takes the roster lock itself, so the two locks
cannot deadlock.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from waitlist.domain.models import Offering, Snapshot
from waitlist.domain.roster import Roster


class InMemoryRosterRepository:
    def __init__(self, offering: Offering) -> None:
        self._committed = Roster(offering)
        self._lock = threading.Lock()

    @property
    def offering(self) -> Offering:
        return self._committed.offering

    @contextmanager
    def transaction(self) -> Iterator[Roster]:
        with self._lock:
            working = self._committed.copy()
            yield working  # if the block raises, `working` is simply discarded (rollback)
            self._committed = working  # commit

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._committed.snapshot()


class InMemoryLearnerDirectory:
    def __init__(self) -> None:
        self._records: dict[str, frozenset[str]] = {}
        self._lock = threading.Lock()

    def completed_courses(self, learner_id: str) -> frozenset[str] | None:
        with self._lock:
            return self._records.get(learner_id)

    def save(self, learner_id: str, completed_courses: frozenset[str]) -> None:
        with self._lock:
            self._records[learner_id] = frozenset(completed_courses)
