"""Application-level errors: the request could not be processed right now.

Both are transient and safe to retry: the transaction never committed, so no state
changed. The HTTP layer maps them to ``503 Service Unavailable``.
"""

from __future__ import annotations

from waitlist.domain.errors import WaitlistError


class ServiceUnavailableError(WaitlistError):
    """Base: a transient failure outside the business rules."""


class DependencyUnavailableError(ServiceUnavailableError):
    """An external dependency (e.g. the learner-records system) failed or timed out.

    Adapters must translate their own I/O errors into this type, so the application
    layer never has to know which technology failed.
    """


class TransactionTimeoutError(ServiceUnavailableError):
    """The offering stayed locked by another transaction for too long."""
