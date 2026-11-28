"""Composition root: the only module that knows the concrete adapters.

Wires an Offering + in-memory adapters into an EnrollmentService. The HTTP app is
added here in Milestone 4 (``app = create_app(build_service(DEFAULT_OFFERING))``).
"""

from __future__ import annotations

from waitlist.application.service import EnrollmentService
from waitlist.domain.models import Offering
from waitlist.infrastructure.memory import InMemoryLearnerDirectory, InMemoryRosterRepository

#: The single offering this slice serves (DESIGN §3). Hard-coded by design: no config engine.
DEFAULT_OFFERING = Offering(
    offering_id="CS201-DEMO",
    course_code="CS201",
    capacity=3,
    prerequisites=frozenset({"CS101"}),
)


def build_service(offering: Offering = DEFAULT_OFFERING) -> EnrollmentService:
    return EnrollmentService(InMemoryRosterRepository(offering), InMemoryLearnerDirectory())
