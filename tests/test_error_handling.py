"""HTTP error handling (DESIGN §7a): every failure returns the unified ResultBody.

transient dependency failure / lock timeout -> 503 + Retry-After, nothing changed
unexpected exception (a bug)                -> 500, logged, no internal details
unknown route / wrong method                -> 404 / 405, same body shape
"""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from waitlist.api.app import create_app
from waitlist.application.service import EnrollmentService
from waitlist.domain.models import Offering
from waitlist.infrastructure.memory import InMemoryRosterRepository
from waitlist.main import build_service

OFFERING = Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"}))
RESULT_KEYS = {
    "outcome",
    "changed",
    "learner_id",
    "status",
    "waitlist_position",
    "promoted",
    "removed_from_waitlist",
    "missing_prerequisites",
    "message",
    "errors",
}


@pytest.fixture
def repo() -> InMemoryRosterRepository:
    return InMemoryRosterRepository(OFFERING, lock_timeout=0.01)


@pytest.fixture
def client(repo, flaky_directory) -> TestClient:
    """L1 holds the only seat, L2 is waitlisted. Server errors become 500 responses."""
    app = create_app(EnrollmentService(repo, flaky_directory))
    client = TestClient(app, raise_server_exceptions=False)
    for learner_id in ("L1", "L2"):
        client.put(f"/learners/{learner_id}", json={"completed_courses": ["CS101"]})
        client.post("/offering/enrollments", json={"learner_id": learner_id})
    return client


def test_records_system_outage_returns_503_with_retry_after_and_rolls_back(client, flaky_directory):
    before = client.get("/offering").json()
    flaky_directory.unavailable_for = {"L2"}  # fails during promotion

    response = client.delete("/offering/enrollments/L1")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    body = response.json()
    assert body.keys() == RESULT_KEYS
    assert (body["outcome"], body["changed"]) == ("service_unavailable", False)
    assert "records system" not in response.text  # detail goes to the log, not the client
    assert "L2" not in response.text  # never reveal another learner's ID
    assert client.get("/offering").json() == before


def test_lock_timeout_returns_503_while_reads_keep_working(client, repo):
    repo._lock.acquire()  # simulate a stuck transaction
    try:
        enroll = client.post("/offering/enrollments", json={"learner_id": "L1"})
        read = client.get("/offering")
    finally:
        repo._lock.release()

    assert (enroll.status_code, enroll.json()["outcome"]) == (503, "service_unavailable")
    assert read.status_code == 200  # readers never wait for writers (copy-on-write)


def test_unexpected_error_returns_generic_500_and_is_logged(client, flaky_directory, caplog):
    before = client.get("/offering").json()
    flaky_directory.fail_with = RuntimeError  # an adapter bug, not a translated error
    flaky_directory.unavailable_for = {"L2"}

    with caplog.at_level(logging.ERROR, logger="waitlist.api.errors"):
        response = client.delete("/offering/enrollments/L1")

    assert response.status_code == 500
    body = response.json()
    assert body.keys() == RESULT_KEYS
    assert (body["outcome"], body["changed"]) == ("internal_error", None)
    assert "records system" not in response.text  # internal details never leak
    assert "unhandled_error DELETE /offering/enrollments/L1" in caplog.text
    flaky_directory.unavailable_for = set()
    assert client.get("/offering").json() == before  # failed inside txn -> rolled back


def test_unknown_route_returns_unified_404(client):
    response = client.get("/no-such-route")

    assert response.status_code == 404
    assert response.json().keys() == RESULT_KEYS
    assert response.json()["outcome"] == "not_found"


def test_wrong_method_returns_unified_405_with_allow_header(client):
    response = client.put("/offering")

    assert response.status_code == 405
    assert response.json()["outcome"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


def test_null_completed_courses_returns_422(client):
    response = client.put("/learners/L9", json={"completed_courses": None})

    assert response.status_code == 422
    assert response.json()["outcome"] == "invalid_request"


def test_app_without_a_service_fails_with_500_not_a_crash():
    app = create_app(build_service(OFFERING))
    del app.state.service  # simulate a wiring bug

    response = TestClient(app, raise_server_exceptions=False).get("/offering")

    assert (response.status_code, response.json()["outcome"]) == (500, "internal_error")


@pytest.mark.parametrize(
    ("method", "path", "body", "location"),
    [
        (
            "put",
            "/learners/L1",
            {"completed_courses": ["CS101", "zz secret zz"]},
            "body.completed_courses.1",
        ),
        ("put", "/learners/L1", {"completed_courses": ["x" * 81]}, "body.completed_courses.0"),
        ("post", "/offering/enrollments", {"learner_id": "zz secret zz"}, "body.learner_id"),
    ],
)
def test_422_states_the_rule_without_echoing_input(client, method, path, body, location):
    response = getattr(client, method)(path, json=body)

    assert response.status_code == 422
    assert "secret" not in response.text
    assert "x" * 81 not in response.text
    assert [e["location"] for e in response.json()["errors"]] == [location]
