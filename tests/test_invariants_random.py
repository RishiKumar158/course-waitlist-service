"""Model-based random testing (AC3, AC4, AC6): thousands of random operation sequences.

Every operation goes through the ``make_service`` proxy, which asserts invariants
I1-I6 after each call. On top of that, each result is compared with an independent
reference model written straight from the spec's decision tables (DESIGN §4.2-4.4),
including the promotion oracle: which learners must be removed and who must be
promoted. Failures report the seed and step, so any case can be replayed.
"""

from __future__ import annotations

import random

from waitlist.domain.models import Outcome

SEEDS = range(200)
STEPS_PER_SEED = 100
LEARNERS = [f"L{i}" for i in range(8)]
COURSES = ["CS101", "MATH100", "PHYS100"]


def expected_enroll(snap, completed, prerequisites, learner_id):
    """Spec decision table for enroll (DESIGN §4.2): (outcome, waitlist_position)."""
    if learner_id not in completed:
        return Outcome.UNKNOWN_LEARNER, None
    if learner_id in snap.enrolled:
        return Outcome.ALREADY_ENROLLED, None
    if learner_id in snap.waitlist:
        return Outcome.ALREADY_WAITLISTED, snap.waitlist.index(learner_id) + 1
    if not prerequisites <= completed[learner_id]:
        return Outcome.PREREQUISITES_NOT_MET, None
    if len(snap.enrolled) < snap.capacity:
        return Outcome.ENROLLED, None
    return Outcome.WAITLISTED, len(snap.waitlist) + 1


def expected_drop(snap, completed, prerequisites, learner_id):
    """Spec decision table for drop + promotion oracle: (outcome, removed, promoted)."""
    if learner_id not in completed:
        return Outcome.UNKNOWN_LEARNER, [], None
    if learner_id in snap.waitlist:
        return Outcome.LEFT_WAITLIST, [], None
    if learner_id not in snap.enrolled:
        return Outcome.NOT_ENROLLED, [], None
    removed = []
    for head in snap.waitlist:  # skip-and-remove ineligible heads, promote first eligible
        if prerequisites <= completed[head]:
            return Outcome.DROPPED, removed, head
        removed.append(head)
    return Outcome.DROPPED, removed, None


def test_random_operation_sequences_match_the_reference_model(make_service):
    for seed in SEEDS:
        rng = random.Random(seed)  # noqa: S311 - seeded, reproducible test data
        prerequisites = frozenset(rng.sample(COURSES, rng.randint(0, 2)))
        svc = make_service(capacity=rng.randint(1, 3), prerequisites=prerequisites)

        for step in range(STEPS_PER_SEED):
            where = f"seed={seed} step={step}"
            learner_id = rng.choice(LEARNERS)
            snap, completed = svc.snapshot(), dict(svc.completed)
            operation = rng.choices(["enroll", "drop", "record"], weights=[5, 3, 2])[0]

            if operation == "record":
                svc.upsert_learner(learner_id, rng.sample(COURSES, rng.randint(0, 3)))
            elif operation == "enroll":
                result = svc.enroll(learner_id)
                expected = expected_enroll(snap, completed, prerequisites, learner_id)
                assert (result.outcome, result.waitlist_position) == expected, where
            else:
                result = svc.drop(learner_id)
                outcome, removed, promoted = expected_drop(
                    snap, completed, prerequisites, learner_id
                )
                assert result.outcome is outcome, where
                assert [r.learner_id for r in result.removed_from_waitlist] == removed, where
                assert result.promoted == promoted, where
