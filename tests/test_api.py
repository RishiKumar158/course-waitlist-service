"""HTTP contract tests (DESIGN §6): status codes, the unified body shape, validation.

Business rules are covered exhaustively in test_service.py; these tests check that the
API translates every outcome correctly and never lets a bad request change state.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from waitlist.api.app import create_app
from waitlist.api.errors import STATUS_BY_OUTCOME
from waitlist.domain.models import Offering, Outcome
from waitlist.main import build_service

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
def client() -> TestClient:
    offering = Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"}))
    return TestClient(create_app(build_service(offering)))


def register(client: TestClient, *learner_ids: str, courses=("CS101",)) -> None:
    for learner_id in learner_ids:
        response = client.put(f"/learners/{learner_id}", json={"completed_courses": list(courses)})
        assert response.status_code == 200


def enroll(client: TestClient, learner_id: str):
    return client.post("/offering/enrollments", json={"learner_id": learner_id})


def drop(client: TestClient, learner_id: str):
    return client.delete(f"/offering/enrollments/{learner_id}")


def state(client: TestClient) -> dict:
    return client.get("/offering").json()


# ---------------------------------------------------------------- read + learners


def test_get_offering_returns_initial_snapshot(client):
    response = client.get("/offering")

    assert response.status_code == 200
    assert response.json() == {
        "offering_id": "CS201-TEST",
        "course_code": "CS201",
        "capacity": 1,
        "prerequisites": ["CS101"],
        "enrolled": [],
        "waitlist": [],
        "seats_available": 1,
        "removals": [],
    }


def test_put_learner_normalises_course_codes(client):
    response = client.put("/learners/L1", json={"completed_courses": [" cs101 ", "MATH100"]})

    assert response.status_code == 200
    assert response.json() == {"learner_id": "L1", "completed_courses": ["CS101", "MATH100"]}


@pytest.mark.parametrize(
    "body",
    [
        {"completed_courses": ["CS 101"]},  # domain validation (InvalidInputError)
        {"completed_courses": "CS101"},  # not a list
        {"completed_courses": [f"C{i}" for i in range(101)]},  # over 100 items
        {"completed_courses": [], "nickname": "x"},  # unknown field
        {},
    ],
)
def test_put_learner_rejects_malformed_record_with_unified_422(client, body):
    response = client.put("/learners/L1", json=body)

    assert response.status_code == 422
    payload = response.json()
    assert payload.keys() == RESULT_KEYS
    assert payload["outcome"] == "invalid_request"
    assert payload["errors"]
    assert enroll(client, "L1").json()["outcome"] == "unknown_learner"  # nothing was saved


# --------------------------------------------------------------------- AC1 - AC4


def test_ac1_enroll_with_free_seat_returns_201(client):
    register(client, "L1")

    response = enroll(client, "L1")

    assert response.status_code == 201
    body = response.json()
    assert body.keys() == RESULT_KEYS
    assert body["outcome"] == "enrolled"
    assert body["changed"] is True
    assert body["status"] == "enrolled"
    assert body["errors"] == []


def test_ac1_missing_prerequisite_returns_409_with_missing_courses(client):
    register(client, "L1", courses=())

    response = enroll(client, "L1")

    assert response.status_code == 409
    assert response.json()["outcome"] == "prerequisites_not_met"
    assert response.json()["missing_prerequisites"] == ["CS101"]
    assert state(client)["enrolled"] == []


def test_ac2_full_course_returns_201_waitlisted_with_position(client):
    register(client, "L1", "L2")
    enroll(client, "L1")

    response = enroll(client, "L2")

    assert response.status_code == 201
    assert (response.json()["outcome"], response.json()["waitlist_position"]) == ("waitlisted", 1)


@pytest.mark.parametrize(
    ("learner_id", "expected"), [("L1", "already_enrolled"), ("L2", "already_waitlisted")]
)
def test_ac2_duplicate_enroll_is_idempotent_200(client, learner_id, expected):
    register(client, "L1", "L2")
    enroll(client, "L1")
    enroll(client, "L2")
    before = state(client)

    response = enroll(client, learner_id)

    assert response.status_code == 200
    assert response.json()["outcome"] == expected
    assert response.json()["changed"] is False
    assert state(client) == before


def test_ac3_drop_returns_200_and_reports_promoted_learner(client):
    register(client, "L1", "L2")
    enroll(client, "L1")
    enroll(client, "L2")

    response = drop(client, "L1")

    assert response.status_code == 200
    assert (response.json()["outcome"], response.json()["promoted"]) == ("dropped", "L2")
    assert state(client)["enrolled"] == ["L2"]


def test_ac4_drop_reports_ineligible_head_removed_and_next_promoted(client):
    register(client, "L1", "L2", "L3")
    for learner_id in ("L1", "L2", "L3"):
        enroll(client, learner_id)
    register(client, "L2", courses=())

    body = drop(client, "L1").json()

    removal = {
        "learner_id": "L2",
        "reason": "prerequisites_not_met",
        "missing_prerequisites": ["CS101"],
    }
    assert body["removed_from_waitlist"] == [removal]
    assert body["promoted"] == "L3"
    assert state(client)["removals"] == [removal]


# --------------------------------------------------------------------------- AC5


def test_ac5_repeated_drop_returns_409_and_changes_nothing(client):
    register(client, "L1")
    enroll(client, "L1")
    drop(client, "L1")
    before = state(client)

    response = drop(client, "L1")

    assert response.status_code == 409
    assert response.json()["outcome"] == "not_enrolled"
    assert state(client) == before


@pytest.mark.parametrize("operation", [enroll, drop])
def test_ac5_unknown_learner_returns_404(client, operation):
    response = operation(client, "NOBODY")

    assert response.status_code == 404
    assert response.json()["outcome"] == "unknown_learner"


def test_ac5_drop_of_waitlisted_learner_returns_200_left_waitlist(client):
    register(client, "L1", "L2")
    enroll(client, "L1")
    enroll(client, "L2")

    response = drop(client, "L2")

    assert response.status_code == 200
    assert response.json()["outcome"] == "left_waitlist"
    assert response.json()["promoted"] is None
    assert state(client)["waitlist"] == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": {"learner_id": "bad id"}},
        {"json": {"learner_id": ""}},
        {"json": {"learner_id": "x" * 65}},
        {"json": {"learner_id": 5}},
        {"json": {}},
        {"json": {"learner_id": "L1", "priority": "high"}},  # extra="forbid"
        {"json": ["L1"]},
        {"content": b"not json", "headers": {"content-type": "application/json"}},
    ],
)
def test_ac5_malformed_enroll_request_returns_unified_422_without_state_change(client, kwargs):
    register(client, "L1")
    before = state(client)

    response = client.post("/offering/enrollments", **kwargs)

    assert response.status_code == 422
    payload = response.json()
    assert payload.keys() == RESULT_KEYS
    assert payload["outcome"] == "invalid_request"
    assert payload["changed"] is False
    assert payload["errors"]
    assert all({"location", "message"} <= e.keys() for e in payload["errors"])
    assert state(client) == before


@pytest.mark.parametrize("bad_path_id", ["bad%20id", "semi;colon", "x" * 65])
def test_ac5_malformed_learner_id_in_path_returns_422(client, bad_path_id):
    register(client, "L1")
    enroll(client, "L1")
    before = state(client)

    response = client.delete(f"/offering/enrollments/{bad_path_id}")

    assert response.status_code == 422
    assert response.json()["outcome"] == "invalid_request"
    assert state(client) == before


# ------------------------------------------------------------------ contract-level


def test_every_domain_outcome_maps_to_an_http_status():
    assert set(STATUS_BY_OUTCOME) == set(Outcome)


def test_end_to_end_readme_scenario():
    """The README demo: capacity 3, revoke a waitlisted learner, drop, observe skip."""
    client = TestClient(create_app(build_service()))  # default offering: CS201, cap 3, CS101
    register(client, "L1", "L2", "L3", "L4", "L5")
    assert [enroll(client, x).json()["outcome"] for x in ("L1", "L2", "L3", "L4", "L5")] == [
        "enrolled",
        "enrolled",
        "enrolled",
        "waitlisted",
        "waitlisted",
    ]
    register(client, "L4", courses=())

    dropped = drop(client, "L1").json()
    again = drop(client, "L1")

    assert dropped["promoted"] == "L5"
    assert [r["learner_id"] for r in dropped["removed_from_waitlist"]] == ["L4"]
    assert again.status_code == 409
    final = state(client)
    assert (final["enrolled"], final["waitlist"], final["seats_available"]) == (
        ["L2", "L3", "L5"],
        [],
        0,
    )


def test_openapi_documents_all_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert set(paths) == {
        "/offering",
        "/learners/{learner_id}",
        "/offering/enrollments",
        "/offering/enrollments/{learner_id}",
    }
