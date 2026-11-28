"""Mutation check: prove the test suite catches real bugs.

Injects one deliberate bug at a time into the source, runs the full test suite, and
records whether it was caught (at least one test failed). Original files are always
restored, even on Ctrl-C.

Usage (from the repository root):  uv run python scripts/mutation_check.py
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SRC = Path("src/waitlist")
ROSTER = SRC / "domain/roster.py"
MEMORY = SRC / "infrastructure/memory.py"
API_ERRORS = SRC / "api/errors.py"
SERVICE = SRC / "application/service.py"
MODELS = SRC / "domain/models.py"


@dataclass(frozen=True)
class Mutation:
    """One deliberate bug: replace ``old`` (must occur exactly once) with ``new``."""

    name: str
    path: Path
    old: str
    new: str


MUTATIONS = [
    Mutation(
        "promotion skips the eligibility re-check",
        ROSTER,
        "missing = self.missing_prerequisites(completed_courses_of(head))",
        "missing = ()",
    ),
    Mutation(
        "promotion is LIFO instead of FIFO",
        ROSTER,
        "head = next(iter(self._waitlist))",
        "head = next(reversed(self._waitlist))",
    ),
    Mutation(
        "duplicate-waitlist check removed",
        ROSTER,
        "        if learner_id in self._waitlist:\n            position = self._position(",
        "        if False:\n            position = self._position(",
    ),
    Mutation(
        "capacity off-by-one (< becomes <=)",
        ROSTER,
        "return len(self._enrolled) < self._offering.capacity",
        "return len(self._enrolled) <= self._offering.capacity",
    ),
    Mutation(
        "transaction mutates committed state (no copy-on-write rollback)",
        MEMORY,
        "            working = self._committed.copy()\n",
        "            working = self._committed\n",
    ),
    Mutation(
        "transaction lock removed (no isolation)",
        MEMORY,
        "    def _locked(self) -> Iterator[None]:\n",
        "    def _locked(self) -> Iterator[None]:\n        yield\n        return\n",
    ),
    Mutation(
        "invariant check before commit removed",
        MEMORY,
        "            if violations := working.invariant_violations():",
        "            if violations := []:",
    ),
    Mutation(
        "domain imports threading (layer violation)",
        ROSTER,
        "from collections.abc import Callable\n",
        "from collections.abc import Callable\nimport threading  # noqa: F401\n",
    ),
    Mutation(
        "repeated drop mapped to 200 instead of 409",
        API_ERRORS,
        "Outcome.NOT_ENROLLED: 409,",
        "Outcome.NOT_ENROLLED: 200,",
    ),
    Mutation(
        "503 handler for transient failures removed",
        API_ERRORS,
        "        ServiceUnavailableError: _on_service_unavailable,\n",
        "",
    ),
    Mutation(
        "unified 404/405 handler removed",
        API_ERRORS,
        "        StarletteHTTPException: _on_http_exception,\n",
        "",
    ),
    Mutation(
        "catch-all 500 handler removed",
        API_ERRORS,
        "        Exception: _on_unexpected_error,\n",
        "",
    ),
    # Regressions for the fresh-context reviewer's findings (AI log entry 15).
    Mutation(
        "roster copy shares the removal audit list (reviewer #5)",
        ROSTER,
        "        clone._removals = list(self._removals)\n",
        "        clone._removals = self._removals\n",
    ),
    Mutation(
        "drop gated on the requester's record again (reviewer #4)",
        SERVICE,
        "            result = roster.drop(learner_id, self._completed_courses_of)\n",
        "            result = (\n"
        "                self._unknown(learner_id)\n"
        "                if self._learners.completed_courses(learner_id) is None\n"
        "                else roster.drop(learner_id, self._completed_courses_of)\n"
        "            )\n",
    ),
    Mutation(
        "503 body echoes internal exception text (reviewer #1)",
        API_ERRORS,
        '"Temporarily unavailable; no changes were made. Retry shortly.",',
        'f"Temporarily unavailable; no changes were made. Retry shortly. ({exc})",',
    ),
    Mutation(
        "422 message echoes the rejected input (reviewer #2)",
        MODELS,
        'raise InvalidInputError(f"course code must be {_ID_RULE} (after trimming)")',
        'raise InvalidInputError(f"invalid course code: {code!r}")',
    ),
]


def run_tests() -> tuple[bool, str]:
    """Run the suite quietly; return (all_passed, summary_line)."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        check=False,
    )
    lines = proc.stdout.strip().splitlines()
    return proc.returncode == 0, lines[-1] if lines else "(no output)"


def main() -> int:
    """Apply each mutation, run the tests, restore. Exit 1 if any mutation survives."""
    originals = {m.path: m.path.read_text() for m in MUTATIONS}
    passed, summary = run_tests()
    if not passed:
        print(f"Baseline suite is failing; fix it first: {summary}")
        return 2

    survivors = []
    try:
        for number, mutation in enumerate(MUTATIONS, start=1):
            source = originals[mutation.path]
            if source.count(mutation.old) != 1:
                print(f"M{number} {mutation.name}: anchor not found exactly once; update script")
                return 2
            mutation.path.write_text(source.replace(mutation.old, mutation.new))
            passed, summary = run_tests()
            mutation.path.write_text(source)  # restore before the next mutation
            verdict = "SURVIVED" if passed else "caught"
            print(f"M{number:<2} {verdict:<8} {mutation.name}  [{summary}]")
            if passed:
                survivors.append(mutation.name)
    finally:
        for path, text in originals.items():
            path.write_text(text)

    print(f"\n{len(MUTATIONS) - len(survivors)}/{len(MUTATIONS)} mutations caught.")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
