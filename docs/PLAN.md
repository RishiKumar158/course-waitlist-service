> Implementation plan produced with AI assistance (Claude Code) on 2026-11-28 and approved by the candidate after one requested revision (see docs/AI_USAGE_LOG.md, entries 6–7). Kept as evidence of task decomposition; docs/DESIGN.md is the authoritative design.

> **Revised after approval:** the module layout below was superseded by a light ports-and-adapters architecture at the candidate's request (AI log entry 11; DESIGN §2). Behaviour, milestones and verification approach are unchanged.

# Plan: Course Waitlist service (AI-assisted engineering assessment), revision 2

## Context
The assessment (`Rishi Kumar_AI_Assessment.pdf`) asks for one bounded slice of a course-registration system: enrollment, dropping, and FIFO waitlist promotion for **one course offering**. Learners are subject to a prerequisite rule. **No starter project was supplied**, so we use the PDF's fallback: a small service with an in-memory store and no frontend or database. Grading favours correct capacity and queue behaviour, focused tests, a proportionate design spec, and a candid record of AI use with the **candidate's own review and verification**, rather than feature count. The timebox is 7–8 hours. The rubric file `Course-Registration-Rubric-Score.md` that the PDF references was not provided (ask for it if possible).

## Decisions (made with the user)
| Topic | Decision |
|---|---|
| Stack | Python + FastAPI (thin HTTP layer) + pytest + ruff; env and lockfile via `uv` |
| Interface | Small HTTP API on top of a framework-free core service class |
| Prerequisite rule | The offering has a set of required course codes. The learner is eligible iff their completed courses include all of them. Course codes are normalised (trimmed, upper-cased); learner IDs are case-sensitive. Checked at enroll **and again at promotion**. Completions can be replaced through the API, so eligibility can change while a learner waits. |
| Ineligible learner at front | **Skip and remove**: removed from the waitlist, removal recorded (reason and missing courses), next learner considered. Eligibility is checked *only when the learner reaches the front*, never eagerly. |
| Waitlisted learner whose eligibility was revoked re-sends enroll | 200 `already_waitlisted` with position **plus a `missing_prerequisites` warning**. No state change. |
| "Enroll only once" | Never two active records at once. A dropped or removed learner may re-request as a fresh request (seat if free, otherwise back of the queue). |
| Drop on a waitlisted learner | Allowed: `left_waitlist`. No seat opens, so no promotion. |
| Enrolled learner whose eligibility is revoked | Stays enrolled (out of scope: retroactive de-enrollment). Documented. |
| Duplicate enroll | Idempotent 200 (`already_enrolled` / `already_waitlisted`, `changed=false`). |
| Drop of a known learner who is neither enrolled nor waitlisted (incl. repeated drop) | 409 `not_enrolled`. Unknown learner gives 404 and a malformed ID gives 422, each with a clear result body. |
| Workflow | `git init`, local commit per milestone (never pushed), Co-Authored-By trailer for transparency. **Stop after every milestone** so the user can review and add notes to the AI log before the commit. `*.pdf` is git-ignored. |

Library check (done in a throwaway venv): fastapi 0.165, pydantic 2.14, uvicorn 0.54 and pytest 9.2 work on Python 3.14.7. Starlette 1.10 deprecates `httpx` for `TestClient`, so we use **`httpx2`** (verified warning-free). Only 3.14 is installed locally. We **verify on 3.12 via `uv run --python 3.12`** before claiming `requires-python >= 3.12`; if that fails, we pin to `>= 3.14`.

## Project layout (all new files)
```
pyproject.toml (uv --package, build backend so `waitlist` imports), uv.lock, .python-version, .gitignore
README.md                        setup, run, test commands, curl demo, limitations
docs/DESIGN.md                   design spec + AC → test traceability table
docs/AI_USAGE_LOG.md             AI prompt and use record
src/waitlist/models.py           Offering (validates capacity ≥ 1), Outcome enum, Result, WaitlistRemoval, Snapshot
src/waitlist/service.py          EnrollmentService: rules, invariants, locking
src/waitlist/api.py              create_app(service) factory + module-level `app`, request/response models, error handler
tests/conftest.py                fixtures, assert_invariants(), eligibility helper
tests/test_service.py            domain behaviour grouped by acceptance criterion (test_acN_*)
tests/test_api.py                HTTP contract: codes, bodies, 422 shape, end-to-end scenario
tests/test_concurrency.py        threaded races against the lock
tests/test_invariants_random.py  seeded random op sequences + promotion oracle
```

## Core design
**State** (inside `EnrollmentService`, guarded by one non-reentrant `threading.Lock`):
- `_learners: dict[id, frozenset[course]]`: a stored copy, so the caller can't mutate it
- `_enrolled: dict[id, None]`: insertion-ordered set of seat holders
- `_waitlist: dict[id, None]`: FIFO with O(1) membership and removal; new entries are appended to the tail
- `_removals: list[WaitlistRemoval]`: audit of skip-and-remove events

**Locking rule:** only public methods take the lock; `_helpers` assume it is held, so there is no deadlock when `drop` calls `_promote`. `snapshot()` returns immutable copies (tuples) taken under the lock. API endpoints are **sync `def`**, so FastAPI runs them in a threadpool. Concurrent requests really race, and the lock is what makes each check-then-act atomic.

**`enroll(id)`, fixed check order:**
1. unknown → `unknown_learner`
2. already enrolled → `already_enrolled`
3. already waitlisted → `already_waitlisted` (+ `missing_prerequisites` if now ineligible)
4. missing prerequisites → `prerequisites_not_met` (also when full, so ineligible learners never join)
5. seat free → `enrolled`
6. else → `waitlisted` (1-based position)

**`drop(id)`:** unknown → `unknown_learner`. Enrolled → remove, `_promote()`, return `dropped` with `promoted` and `removed_from_waitlist`. Waitlisted → `left_waitlist`. Else → `not_enrolled`.

**`_promote()`** is the only path from the waitlist to a seat. While there is a free seat and the waitlist is non-empty: pop the head. If prerequisites are missing, record the removal and continue; otherwise enroll the head.

**Invariants** (asserted after every operation in the tests):
I1 enrolled ≤ capacity · I2 enrolled ∩ waitlist = ∅ · I3 no duplicate records · I4 waitlist non-empty ⇒ no free seat · I5 everyone admitted was eligible at the moment of admission · I6 remaining waitlist entries keep their relative order; new ones go to the tail.

**HTTP API** (single offering; `/offering` is singular by design, and `/offerings/{id}` is noted as the extension point):
| Method & path | Purpose | Responses |
|---|---|---|
| `GET /offering` | snapshot: capacity, prerequisites, enrolled, waitlist (ordered), seats_available, removals | 200 |
| `PUT /learners/{learner_id}` `{completed_courses}` | create or replace completions (stand-in for an academic-records system) | 200 |
| `POST /offering/enrollments` `{learner_id}` | enroll, or waitlist if full | 201 enrolled/waitlisted · 200 already_* · 404 · 409 prerequisites_not_met · 422 |
| `DELETE /offering/enrollments/{learner_id}` | drop, or leave the waitlist | 200 dropped/left_waitlist · 404 · 409 not_enrolled · 422 |

- **One body shape for every response**, including errors: `outcome, changed, learner_id, status (enrolled|waitlisted|none), waitlist_position, promoted, removed_from_waitlist[], missing_prerequisites[], message`.
- A custom `RequestValidationError` handler turns FastAPI's default `{"detail": …}` into `outcome: "invalid_request"` with an `errors` list.
- Request models use `extra="forbid"`. IDs and course codes match `^[A-Za-z0-9_-]{1,64}$`, and `completed_courses` is limited to 100 items.
- The default offering is hard-coded: `CS201`, capacity 3, prerequisite `CS101`. There is no env config (avoids anything resembling a policy engine). OpenAPI docs at `/docs` give reviewers a click-through test UI.

## Test plan (highlights)
- **Service tests per AC:**
  - seat available, or prerequisite failure with seats free (AC1)
  - full → waitlisted; duplicate enroll when enrolled or waitlisted keeps the same record and position (AC2)
  - FIFO across several drops (AC3)
  - ineligible at front is removed and the next eligible learner promoted; all-ineligible waitlist leaves the seat free and the waitlist empty; a removed learner is not reconsidered on the next drop; a removed learner who becomes eligible again re-requests and goes to the back (AC4)
  - repeated drop, unknown learner, drop of a waitlisted learner (AC5)
  - re-enroll after drop, with an empty waitlist (gets a seat) and a non-empty one (goes to the back)
- **Every rejection test asserts the snapshot is unchanged** (AC5: no state corruption).
- **API tests:** status and body for each outcome; the 422 body has the unified shape; `extra` fields are rejected; an end-to-end scenario.
- **Concurrency:** (a) 50 distinct eligible learners on capacity 5 → exactly 5 enrolled and 45 waitlisted, invariants hold; (b) one learner × 20 concurrent enrolls → exactly one `enrolled`; (c) concurrent drops of one learner → exactly one `dropped` and exactly one promotion. All threads are released together by a `threading.Barrier`.
- **Widening the race correctly:** in the test, swap `_enrolled` and `_waitlist` for a `SlowDict` whose `__setitem__` sleeps about 1 ms before writing. That puts the delay *between* the capacity or duplicate check and the write, so the lock-removal mutation check fails reliably. There are no test hooks in production code.
- **Random invariant test:** 200 seeds × 100 ops (enroll, drop, upsert-completions), with the seed printed on failure. Invariants are checked after every op, plus a **promotion oracle** on each drop. From the pre-drop snapshot and learner records it computes the expected `removed` (the ineligible learners before the first eligible one) and the expected `promoted` (the first eligible one), then compares.

## Milestones (each: tests green → stop for user review and AI-log notes → commit)
1. **Scaffold** (~20m): git init, `uv init --package`, deps (fastapi, uvicorn; dev: pytest, httpx2, ruff), smoke test.
2. **Design spec and AI log** (~60m): `DESIGN.md` (boundary, data/API, invariants, promotion rule, concurrency and persistence, assumptions and tradeoffs, AC→test table). Back-fill the AI log: PDF summary, fallback clarification, decision questions, httpx2 research, plan v1, **the user-requested second review and what it caught**, revision 2.
3. **Domain service, tests first** (~2h): `test_service.py` from the ACs, then models and service until green.
4. **HTTP layer** (~60m): `api.py`, error handler, `test_api.py`.
5. **Hardening** (~60m): concurrency and random-invariant tests, then mutation checks.
6. **Independent review** (~45m): the user reads the full diff and records findings. Optional `/code-review` second read. Fix and re-run.
7. **Docs and final check** (~45m): README, limitations, final AI log, fresh-environment run, 3.12 check.

## AI usage log format (`docs/AI_USAGE_LOG.md`)
One entry per AI-assisted activity:
- #, date, activity
- prompt (verbatim, no secrets or personal data)
- AI response summary or excerpt
- decision: Accepted / Edited / Rejected, with the reason
- files or decisions informed
- verification evidence (test names, command output, mutation results)
- **candidate review notes**, written by the user, not by AI

## Verification
- `uv sync && uv run pytest -q`: all green. `uv run ruff check . && uv run ruff format --check .` is clean.
- **Mutation checks** (record the results, then revert): remove the lock → the concurrency test fails (run 5×); change promotion to LIFO → the FIFO test fails; skip the re-check at promotion → the ineligible-at-front test fails; skip the duplicate check → the AC2 test fails.
- **Manual run:** start with `uv run uvicorn waitlist.api:app` (single worker by default), then run the README curl script. Register L1–L5, all with CS101 → L1–L3 fill the seats → L4 and L5 are waitlisted → replace L4's completions with none → drop L1 → the response shows L4 removed (`prerequisites_not_met`) and L5 promoted → repeat the drop and get 409 → `GET /offering` confirms the state. Paste the transcript into the AI log.
- **Fresh environment:** delete `.venv`, `uv sync`, run the tests; also `uv run --python 3.12 pytest`.

## Limitations to document
- In-memory only, so state is lost on restart.
- The single-process lock does not survive multiple workers or instances; a real system needs DB transactions or row locks.
- No authentication: any caller can drop any learner.
- Eligibility is checked only at the front, so a revoked learner stays queued, and is warned if they re-request.
- Enrolled learners are never re-checked.
- Capacity is fixed.
- No seat-offer or acceptance window, and no notifications.
- The removal audit grows without bound.
