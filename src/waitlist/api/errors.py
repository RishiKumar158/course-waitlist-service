"""Outcome -> HTTP status mapping and exception handlers (DESIGN §6, §7a).

One table decides every business status code, and every error, whatever its source,
is returned as a ``ResultBody``, so clients only ever parse one shape.

    InvalidInputError / RequestValidationError  -> 422 invalid_request
    ServiceUnavailableError (transient)          -> 503 service_unavailable + Retry-After
    Starlette HTTPException (unknown route...)   -> 404 / 405 / other, same shape
    anything else (a bug)                        -> 500 internal_error, logged, no details
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Final

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from waitlist.api.schemas import ErrorDetail, ErrorOutcome, ResultBody
from waitlist.application.errors import ServiceUnavailableError
from waitlist.domain.errors import InvalidInputError
from waitlist.domain.models import Outcome

logger = logging.getLogger(__name__)

STATUS_BY_OUTCOME: Final[dict[Outcome, int]] = {
    Outcome.ENROLLED: 201,  # new record created
    Outcome.WAITLISTED: 201,  # new record created
    Outcome.ALREADY_ENROLLED: 200,  # idempotent duplicate
    Outcome.ALREADY_WAITLISTED: 200,  # idempotent duplicate
    Outcome.DROPPED: 200,
    Outcome.LEFT_WAITLIST: 200,
    Outcome.UNKNOWN_LEARNER: 404,
    Outcome.PREREQUISITES_NOT_MET: 409,  # well-formed, but violates a business rule
    Outcome.NOT_ENROLLED: 409,  # well-formed, but conflicts with current state
}

_OUTCOME_BY_HTTP_STATUS: Final = {
    404: ErrorOutcome.NOT_FOUND,
    405: ErrorOutcome.METHOD_NOT_ALLOWED,
}
RETRY_AFTER_SECONDS: Final = 1


def http_status_for(outcome: Outcome) -> int:
    """Return the HTTP status code for a domain outcome."""
    return STATUS_BY_OUTCOME[outcome]


def _respond(
    status_code: int, body: ResultBody, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body), headers=headers)


def _on_request_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Keep only location + message: pydantic's raw error dicts can contain the
    # offending input and non-JSON-serialisable context objects.
    errors = [
        ErrorDetail(
            location=".".join(str(part) for part in err.get("loc", ())),
            message=str(err.get("msg", "invalid value")),
        )
        for err in exc.errors()
    ]
    body = ResultBody.error(
        ErrorOutcome.INVALID_REQUEST, "Request validation failed.", errors=errors
    )
    return _respond(422, body)


def _on_invalid_input(_: Request, exc: InvalidInputError) -> JSONResponse:
    errors = [ErrorDetail(location="body", message=str(exc))]
    body = ResultBody.error(
        ErrorOutcome.INVALID_REQUEST, "Request validation failed.", errors=errors
    )
    return _respond(422, body)


def _on_service_unavailable(request: Request, exc: ServiceUnavailableError) -> JSONResponse:
    # The exception text may name internal hosts or other learners: log it, never return it.
    logger.warning("service_unavailable %s %s: %s", request.method, request.url.path, exc)
    body = ResultBody.error(
        ErrorOutcome.SERVICE_UNAVAILABLE,
        "Temporarily unavailable; no changes were made. Retry shortly.",
    )
    return _respond(503, body, headers={"Retry-After": str(RETRY_AFTER_SECONDS)})


def _on_http_exception(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    outcome = _OUTCOME_BY_HTTP_STATUS.get(exc.status_code, ErrorOutcome.HTTP_ERROR)
    body = ResultBody.error(outcome, str(exc.detail))
    # Preserve framework headers, e.g. "Allow" on a 405.
    return _respond(exc.status_code, body, headers=exc.headers)


def _on_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Handlers run after the except block has exited, so pass the exception explicitly.
    logger.error("unhandled_error %s %s", request.method, request.url.path, exc_info=exc)
    # Never echo internal details to the client. Whether state changed is unknown in
    # general, so `changed` is None (errors inside a transaction are rolled back).
    body = ResultBody.error(
        ErrorOutcome.INTERNAL_ERROR,
        "An unexpected error occurred. Check GET /offering for the current state.",
        changed=None,
    )
    return _respond(500, body)


def install_error_handlers(app: FastAPI) -> None:
    """Register every handler above on the app."""
    # Starlette types handlers as (Request, Exception); ours accept narrower subclasses.
    handlers = {
        RequestValidationError: _on_request_validation_error,
        InvalidInputError: _on_invalid_input,
        ServiceUnavailableError: _on_service_unavailable,
        StarletteHTTPException: _on_http_exception,
        Exception: _on_unexpected_error,
    }
    for exc_type, handler in handlers.items():
        app.add_exception_handler(exc_type, handler)  # type: ignore[arg-type]
