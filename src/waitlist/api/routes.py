"""Endpoints: translate HTTP <-> EnrollmentService use cases. No business rules here.

Endpoints are deliberately synchronous ``def``: FastAPI runs them in a threadpool, so
concurrent requests genuinely race, and the repository's transaction lock is what
keeps each operation atomic (DESIGN §7).
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Path, Request, Response

from waitlist.api.errors import http_status_for
from waitlist.api.schemas import (
    EnrollmentRequest,
    LearnerRecordBody,
    LearnerRecordRequest,
    OfferingBody,
    ResultBody,
)
from waitlist.application.service import EnrollmentService
from waitlist.domain.models import ID_PATTERN

router = APIRouter()


def get_service(request: Request) -> EnrollmentService:
    """FastAPI dependency: the service instance installed by ``create_app``.

    Raises:
        TypeError: if the app was built without a service (a wiring bug -> 500).
    """
    service = getattr(request.app.state, "service", None)
    if not isinstance(service, EnrollmentService):
        raise TypeError("app.state.service is not an EnrollmentService; use create_app()")
    return service


Service = Annotated[EnrollmentService, Depends(get_service)]
LearnerIdPath = Annotated[str, Path(pattern=ID_PATTERN, examples=["L1"])]

# OpenAPI documentation of the non-2xx responses (all share the ResultBody shape).
_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    404: {"model": ResultBody, "description": "Unknown learner"},
    409: {"model": ResultBody, "description": "Business-rule or state conflict"},
    422: {"model": ResultBody, "description": "Malformed request (invalid_request)"},
    503: {"model": ResultBody, "description": "Transient failure; safe to retry"},
}


@router.get("/offering", summary="Offering state snapshot", responses={503: _ERROR_RESPONSES[503]})
def get_offering(service: Service) -> OfferingBody:
    """Return seats, the ordered waitlist, and the removal audit."""
    return OfferingBody.from_snapshot(service.snapshot())


@router.put(
    "/learners/{learner_id}",
    summary="Create or replace a learner's completed courses",
    responses={k: _ERROR_RESPONSES[k] for k in (422, 503)},
)
def put_learner(
    learner_id: LearnerIdPath, body: LearnerRecordRequest, service: Service
) -> LearnerRecordBody:
    """Stand-in for the external academic-records system (sets eligibility)."""
    record = service.upsert_learner(learner_id, body.completed_courses)
    return LearnerRecordBody(
        learner_id=record.learner_id, completed_courses=list(record.completed_courses)
    )


@router.post(
    "/offering/enrollments",
    status_code=201,  # documented default; overridden per outcome below
    summary="Enroll, or join the waitlist if full",
    responses={
        200: {"model": ResultBody, "description": "Duplicate request (idempotent)"},
        **_ERROR_RESPONSES,
    },
)
def enroll(body: EnrollmentRequest, service: Service, response: Response) -> ResultBody:
    """Enroll the learner (201), waitlist them (201), or report why not."""
    result = service.enroll(body.learner_id)
    response.status_code = http_status_for(result.outcome)
    return ResultBody.from_result(result)


@router.delete(
    "/offering/enrollments/{learner_id}",
    summary="Drop (promotes from waitlist) or leave the waitlist",
    responses=_ERROR_RESPONSES,
)
def drop(learner_id: LearnerIdPath, service: Service, response: Response) -> ResultBody:
    """Drop the learner; the response reports who was promoted or removed."""
    result = service.drop(learner_id)
    response.status_code = http_status_for(result.outcome)
    return ResultBody.from_result(result)
