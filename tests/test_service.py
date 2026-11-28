"""Domain tests for EnrollmentService, grouped by acceptance criterion (see docs/DESIGN.md §10).

Every call made through the ``make_service`` proxy also checks invariants I1-I6 and that
``changed=False`` results left the state byte-for-byte unchanged (see conftest.py).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from waitlist.domain.errors import InvalidInputError
from waitlist.domain.models import (
    Offering,
    Outcome,
    RemovalReason,
    Status,
    WaitlistRemoval,
)
from waitlist.main import build_service

# --------------------------------------------------------------------------- AC1
# Enrollment succeeds when capacity remains and the learner satisfies the prerequisite rule.


def test_ac1_enrolls_when_seat_available(make_service):
    svc = make_service(capacity=2)
    svc.register("L1")

    result = svc.enroll("L1")

    assert result.outcome is Outcome.ENROLLED
    assert result.changed is True
    assert result.status is Status.ENROLLED
    assert result.waitlist_position is None
    assert result.message
    snap = svc.snapshot()
    assert snap.enrolled == ("L1",)
    assert snap.seats_available == 1


def test_ac1_rejects_missing_prerequisite_even_with_seats_available(make_service):
    svc = make_service(capacity=2)
    svc.register("L1", courses=())
    before = svc.snapshot()

    result = svc.enroll("L1")

    assert result.outcome is Outcome.PREREQUISITES_NOT_MET
    assert result.changed is False
    assert result.status is Status.NONE
    assert result.missing_prerequisites == ("CS101",)
    assert svc.snapshot() == before


def test_ac1_every_prerequisite_is_required(make_service):
    svc = make_service(prerequisites=("CS101", "MATH100"))
    svc.register("L1", courses=("CS101",))

    result = svc.enroll("L1")

    assert result.outcome is Outcome.PREREQUISITES_NOT_MET
    assert result.missing_prerequisites == ("MATH100",)


def test_ac1_no_prerequisites_means_everyone_is_eligible(make_service):
    svc = make_service(prerequisites=())
    svc.register("L1", courses=())

    assert svc.enroll("L1").outcome is Outcome.ENROLLED


def test_ac1_course_codes_are_normalised(make_service):
    svc = make_service(prerequisites=("cs101",))
    svc.register("L1", courses=("  Cs101 ",))

    assert svc.enroll("L1").outcome is Outcome.ENROLLED


# --------------------------------------------------------------------------- AC2
# When full, an eligible learner joins the waitlist once; duplicates create no records.


def test_ac2_full_course_waitlists_eligible_learners_in_arrival_order(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll("L1")

    second, third = svc.enroll("L2"), svc.enroll("L3")

    assert (second.outcome, second.status, second.waitlist_position) == (
        Outcome.WAITLISTED,
        Status.WAITLISTED,
        1,
    )
    assert (third.outcome, third.waitlist_position) == (Outcome.WAITLISTED, 2)
    assert svc.snapshot().waitlist == ("L2", "L3")


def test_ac2_duplicate_enroll_when_enrolled_is_idempotent(make_service):
    svc = make_service(capacity=2)
    svc.register("L1")
    svc.enroll("L1")
    before = svc.snapshot()

    result = svc.enroll("L1")

    assert result.outcome is Outcome.ALREADY_ENROLLED
    assert result.changed is False
    assert result.status is Status.ENROLLED
    assert svc.snapshot() == before


def test_ac2_duplicate_enroll_when_waitlisted_keeps_position(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    before = svc.snapshot()

    result = svc.enroll("L3")

    assert result.outcome is Outcome.ALREADY_WAITLISTED
    assert result.changed is False
    assert result.waitlist_position == 2
    assert result.missing_prerequisites == ()
    assert svc.snapshot() == before


def test_ac2_reported_position_reflects_queue_movement(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.drop("L1")  # L2 promoted, L3 moves to the head

    assert svc.enroll("L3").waitlist_position == 1


# --------------------------------------------------------------------------- AC3
# Dropping opens a seat and promotes the earliest eligible waitlisted learner.


def test_ac3_drop_opens_seat_and_promotes_earliest_waitlisted(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")

    result = svc.drop("L1")

    assert result.outcome is Outcome.DROPPED
    assert result.changed is True
    assert result.status is Status.NONE
    assert result.promoted == "L2"
    assert result.removed_from_waitlist == ()
    snap = svc.snapshot()
    assert snap.enrolled == ("L2",)
    assert snap.waitlist == ("L3",)


def test_ac3_fifo_order_across_multiple_drops(make_service):
    svc = make_service(capacity=2)
    svc.register("L1", "L2", "L3", "L4", "L5")
    svc.enroll_all("L1", "L2", "L3", "L4", "L5")

    promoted = [svc.drop(x).promoted for x in ("L1", "L2", "L3")]

    assert promoted == ["L3", "L4", "L5"]
    snap = svc.snapshot()
    assert snap.enrolled == ("L4", "L5")
    assert snap.waitlist == ()


def test_ac3_drop_with_empty_waitlist_leaves_seat_open(make_service):
    svc = make_service(capacity=2)
    svc.register("L1")
    svc.enroll("L1")

    result = svc.drop("L1")

    assert result.outcome is Outcome.DROPPED
    assert result.promoted is None
    assert svc.snapshot().seats_available == 2


# --------------------------------------------------------------------------- AC4
# An ineligible learner is never enrolled or promoted. Policy (DESIGN A2): an ineligible
# learner at the HEAD of the waitlist when a seat opens is skipped AND removed. Eligibility
# is re-checked only when the learner reaches the head.


def test_ac4_full_course_rejects_ineligible_learner_without_waitlisting(make_service):
    svc = make_service(capacity=1)
    svc.register("L1")
    svc.register("L2", courses=())
    svc.enroll("L1")
    before = svc.snapshot()

    result = svc.enroll("L2")

    assert result.outcome is Outcome.PREREQUISITES_NOT_MET
    assert svc.snapshot() == before


def test_ac4_ineligible_head_is_removed_and_next_eligible_promoted(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.upsert_learner("L2", [])  # L2's prerequisite revoked while waiting

    result = svc.drop("L1")

    expected = WaitlistRemoval("L2", RemovalReason.PREREQUISITES_NOT_MET, ("CS101",))
    assert result.promoted == "L3"
    assert result.removed_from_waitlist == (expected,)
    snap = svc.snapshot()
    assert snap.enrolled == ("L3",)
    assert snap.waitlist == ()
    assert snap.removals == (expected,)


def test_ac4_consecutive_ineligible_heads_are_all_skipped_in_order(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3", "L4")
    svc.enroll_all("L1", "L2", "L3", "L4")
    svc.upsert_learner("L2", [])
    svc.upsert_learner("L3", [])

    result = svc.drop("L1")

    assert [r.learner_id for r in result.removed_from_waitlist] == ["L2", "L3"]
    assert result.promoted == "L4"


def test_ac4_all_ineligible_waitlist_leaves_seat_open_and_waitlist_empty(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.upsert_learner("L2", [])
    svc.upsert_learner("L3", [])

    result = svc.drop("L1")

    assert result.promoted is None
    assert len(result.removed_from_waitlist) == 2
    snap = svc.snapshot()
    assert snap.enrolled == ()
    assert snap.waitlist == ()
    assert snap.seats_available == 1


def test_ac4_ineligible_learner_behind_eligible_head_is_not_removed_early(make_service):
    """Consistency of the 'checked at the head' rule: no eager removal."""
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.upsert_learner("L3", [])

    result = svc.drop("L1")

    assert result.promoted == "L2"
    assert result.removed_from_waitlist == ()
    assert svc.snapshot().waitlist == ("L3",)


def test_ac4_removed_learner_is_not_reconsidered_on_a_later_drop(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3", "L4")
    svc.enroll_all("L1", "L2", "L3", "L4")
    svc.upsert_learner("L2", [])
    svc.drop("L1")  # L2 removed, L3 promoted
    svc.upsert_learner("L2", ["CS101"])  # eligible again, but no longer queued

    result = svc.drop("L3")

    assert result.promoted == "L4"
    assert "L2" not in svc.snapshot().enrolled + svc.snapshot().waitlist


def test_ac4_removed_learner_rejoins_at_back_once_eligible(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3", "L4")
    svc.enroll_all("L1", "L2", "L3", "L4")
    svc.upsert_learner("L2", [])
    svc.drop("L1")  # L2 removed, L3 promoted; waitlist = (L4,)
    svc.upsert_learner("L2", ["CS101"])

    result = svc.enroll("L2")

    assert (result.outcome, result.waitlist_position) == (Outcome.WAITLISTED, 2)
    assert svc.snapshot().waitlist == ("L4", "L2")


def test_ac4_revoked_waitlisted_learner_is_warned_on_repeat_request(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2")
    svc.enroll_all("L1", "L2")
    svc.upsert_learner("L2", [])
    before = svc.snapshot()

    result = svc.enroll("L2")

    assert result.outcome is Outcome.ALREADY_WAITLISTED
    assert result.changed is False
    assert result.waitlist_position == 1
    assert result.missing_prerequisites == ("CS101",)
    assert svc.snapshot() == before  # still queued: no eager removal


def test_ac4_enrolled_learner_keeps_seat_when_prerequisite_revoked(make_service):
    """DESIGN A5: no retroactive de-enrollment."""
    svc = make_service(capacity=1)
    svc.register("L1")
    svc.enroll("L1")
    svc.upsert_learner("L1", [])

    assert svc.enroll("L1").outcome is Outcome.ALREADY_ENROLLED
    assert svc.snapshot().enrolled == ("L1",)


# --------------------------------------------------------------------------- AC5
# Invalid requests and duplicate drops return clear results without corrupting state.


def test_ac5_repeated_drop_returns_not_enrolled_and_changes_nothing(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2")
    svc.enroll_all("L1", "L2")
    svc.drop("L1")  # L2 promoted
    before = svc.snapshot()

    result = svc.drop("L1")

    assert result.outcome is Outcome.NOT_ENROLLED
    assert result.changed is False
    assert result.promoted is None
    assert result.message
    assert svc.snapshot() == before


def test_ac5_drop_of_registered_learner_who_never_enrolled(make_service):
    svc = make_service()
    svc.register("L1")

    assert svc.drop("L1").outcome is Outcome.NOT_ENROLLED


@pytest.mark.parametrize("operation", ["enroll", "drop"])
def test_ac5_unknown_learner_is_reported_without_state_change(make_service, operation):
    svc = make_service()
    svc.register("L1")
    svc.enroll("L1")
    before = svc.snapshot()

    result = getattr(svc, operation)("NOBODY")

    assert result.outcome is Outcome.UNKNOWN_LEARNER
    assert result.changed is False
    assert result.status is Status.NONE
    assert svc.snapshot() == before


def test_ac5_drop_of_waitlisted_learner_leaves_waitlist_without_promotion(make_service):
    """DESIGN A4."""
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")

    result = svc.drop("L2")

    assert result.outcome is Outcome.LEFT_WAITLIST
    assert result.changed is True
    assert result.promoted is None
    snap = svc.snapshot()
    assert snap.enrolled == ("L1",)
    assert snap.waitlist == ("L3",)


BAD_IDS = ["", " ", "has space", "semi;colon", "x" * 65, "L1\n", None, 42]


@pytest.mark.parametrize("bad_id", BAD_IDS)
@pytest.mark.parametrize("operation", ["enroll", "drop"])
def test_ac5_malformed_learner_id_is_rejected_without_state_change(operation, bad_id):
    service = build_service(Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"})))
    service.upsert_learner("L1", ["CS101"])
    service.enroll("L1")
    before = service.snapshot()

    with pytest.raises(InvalidInputError):
        getattr(service, operation)(bad_id)

    assert service.snapshot() == before


@pytest.mark.parametrize(
    ("learner_id", "courses"),
    [("bad id", ["CS101"]), ("L1", ["CS 101"]), ("L1", [""]), ("L1", "CS101")],
)
def test_ac5_malformed_learner_record_is_rejected(learner_id, courses):
    service = build_service(Offering("CS201-TEST", "CS201", 1, frozenset({"CS101"})))

    with pytest.raises(InvalidInputError):
        service.upsert_learner(learner_id, courses)

    assert service.snapshot().enrolled == ()


# ------------------------------------------------------------------- DESIGN A3
# "Enroll only once" = never two active records; a fresh request after drop is allowed.


def test_reenroll_after_drop_gets_seat_when_waitlist_empty(make_service):
    svc = make_service(capacity=1)
    svc.register("L1")
    svc.enroll("L1")
    svc.drop("L1")

    assert svc.enroll("L1").outcome is Outcome.ENROLLED


def test_reenroll_after_drop_goes_to_back_when_full(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.drop("L1")  # L2 promoted, waitlist = (L3,)

    result = svc.enroll("L1")

    assert (result.outcome, result.waitlist_position) == (Outcome.WAITLISTED, 2)
    assert svc.snapshot().waitlist == ("L3", "L1")


def test_rejoining_after_leaving_waitlist_goes_to_back(make_service):
    svc = make_service(capacity=1)
    svc.register("L1", "L2", "L3")
    svc.enroll_all("L1", "L2", "L3")
    svc.drop("L2")

    svc.enroll("L2")

    assert svc.snapshot().waitlist == ("L3", "L2")


# ----------------------------------------------------- Offering + data integrity


@pytest.mark.parametrize("capacity", [0, -1, True, 1.5, "3"])
def test_offering_rejects_invalid_capacity(capacity):
    with pytest.raises(InvalidInputError):
        Offering("CS201-TEST", "CS201", capacity, frozenset())


def test_offering_rejects_course_as_its_own_prerequisite():
    with pytest.raises(InvalidInputError):
        Offering("CS201-TEST", "CS201", 1, frozenset({"cs201"}))


def test_snapshot_and_stored_records_cannot_be_mutated_from_outside(make_service):
    svc = make_service(capacity=1)
    courses = ["CS101"]
    svc.service.upsert_learner("L1", courses)
    courses.clear()  # caller mutates its own list afterwards

    assert svc.service.enroll("L1").outcome is Outcome.ENROLLED
    snap = svc.snapshot()
    svc.service.upsert_learner("L2", ["CS101"])
    svc.service.enroll("L2")  # later changes...

    assert (snap.enrolled, snap.waitlist) == (("L1",), ())  # ...never alter an old snapshot
    with pytest.raises(FrozenInstanceError):
        snap.enrolled = ()  # type: ignore[misc]
