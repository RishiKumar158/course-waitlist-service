"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from waitlist.api.errors import install_error_handlers
from waitlist.api.routes import router
from waitlist.application.service import EnrollmentService


def create_app(service: EnrollmentService) -> FastAPI:
    """Build the HTTP app around ``service``.

    The service is injected rather than created here, so every test can get a fresh,
    isolated app and the API layer never depends on concrete storage adapters.
    """
    app = FastAPI(
        title="Course Waitlist",
        version="0.1.0",
        description=(
            "Enrollment, drop, and FIFO waitlist promotion for a single course offering. "
            "Ineligible learners at the head of the waitlist are skipped and removed."
        ),
    )
    app.state.service = service
    app.include_router(router)
    install_error_handlers(app)
    return app
