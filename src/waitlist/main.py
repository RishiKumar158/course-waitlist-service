"""Composition root: the only module that knows the concrete adapters.

Wires an Offering + in-memory adapters into an EnrollmentService and exposes the ASGI
``app`` for uvicorn:  ``uv run uvicorn waitlist.main:app``
"""

from __future__ import annotations

import logging
from typing import Final

from fastapi import FastAPI

from waitlist.api.app import create_app
from waitlist.application.service import EnrollmentService
from waitlist.domain.models import Offering
from waitlist.infrastructure.memory import InMemoryLearnerDirectory, InMemoryRosterRepository

#: The single offering this slice serves (DESIGN §3). Hard-coded by design: no config engine.
DEFAULT_OFFERING: Final = Offering(
    offering_id="CS201-DEMO",
    course_code="CS201",
    capacity=3,
    prerequisites=frozenset({"CS101"}),
)

LOG_FORMAT: Final = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def build_service(offering: Offering = DEFAULT_OFFERING) -> EnrollmentService:
    """Return a fresh service backed by new, empty in-memory adapters."""
    return EnrollmentService(InMemoryRosterRepository(offering), InMemoryLearnerDirectory())


def build_app() -> FastAPI:
    """Configure logging and build the production app (single offering, in-memory)."""
    # No-op if the root logger already has handlers (e.g. configured by the host).
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    return create_app(build_service())


app = build_app()
