"""Domain exception hierarchy.

Expected business outcomes (full course, duplicate request, missing prerequisite...)
are NOT exceptions: they are returned as ``Result`` values. Exceptions are reserved
for input that is malformed and for bugs.
"""

from __future__ import annotations


class WaitlistError(Exception):
    """Base class for every error raised by this package."""


class InvalidInputError(WaitlistError, ValueError):
    """Malformed input (bad ID, course code or offering config). Never changes state.

    Also a ``ValueError`` so generic callers can treat it as one.
    """


class InvariantViolationError(WaitlistError, RuntimeError):
    """A roster invariant (DESIGN §5) would be broken. Always indicates a bug.

    Raised before commit, so the corrupt state is rolled back instead of saved.
    """
