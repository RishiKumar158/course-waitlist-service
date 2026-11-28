# Course Waitlist Service

Enrollment, dropping, and **FIFO waitlist promotion** for a single course offering, with a prerequisite rule. This is a small HTTP service (FastAPI) with an in-memory store, built as a bounded, AI-assisted engineering exercise.

**128 tests** · **`mypy --strict` clean** · **16/16 injected bugs caught** by the mutation check · verified on Python 3.12, 3.13 and 3.14

---

## Quick start

**Prerequisites:** Python 3.12+ and [uv](https://docs.astral.sh/uv/) (recommended), or pip 25.1+.

```bash
uv sync                          # create .venv and install the locked dependencies
uv run pytest                    # run the test suite (128 tests, ~2 s)
```

Run the service and try it:

```bash
uv run uvicorn waitlist.main:app # http://127.0.0.1:8000 · interactive API docs at /docs
./scripts/demo.sh                # in a second terminal: end-to-end curl walkthrough
```

Port 8000 already in use? Pick another one and point the demo at it:
`uv run uvicorn waitlist.main:app --port 8123` and `BASE_URL=http://127.0.0.1:8123 ./scripts/demo.sh`.

<details>
<summary>Without uv (plain pip)</summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e . --group dev     # needs pip >= 25.1 (dependency groups)
pytest
uvicorn waitlist.main:app
```
</details>

## Commands used to execute the tests

| Command | What it runs |
|---|---|
| `uv run pytest` | The full suite: 128 tests |
| `uv run pytest -k ac4 -v` | Only the tests for one acceptance criterion (names are `test_acN_*`) |
| `uv run pytest tests/test_concurrency.py -v` | Barrier-synchronised race tests |
| `./scripts/check.sh` | **Every quality gate:** ruff lint, ruff format check, `mypy --strict`, pytest |
| `./scripts/check.sh --mutation` | The above plus the mutation check (injects 16 bugs one at a time; all must be caught; ~20 s) |
| `UV_PROJECT_ENVIRONMENT=/tmp/venv312 uv run --python 3.12 pytest` | The suite on another Python version (uv downloads it) |

## What it does

There is one offering, configured in `src/waitlist/main.py`: **CS201, capacity 3, prerequisite CS101**.

| Request | Result |
|---|---|
| Enroll, seat free, prerequisites met | **Enrolled** |
| Enroll, course full, prerequisites met | **Waitlisted** at the tail (FIFO) |
| Enroll, prerequisites missing | **Rejected**, and never waitlisted |
| Enroll again (already enrolled or waitlisted) | **Idempotent**: same record, same position, nothing changes |
| Drop, enrolled | Seat freed, then the **earliest eligible** waitlisted learner is promoted |
| Drop, waitlisted | Leaves the waitlist; no seat opens, so no promotion |
| Drop, neither (including a repeated drop) | **Rejected**, nothing changes |

**Ineligible-learner policy: skip and remove.** Eligibility is checked at enroll time *and again when a seat opens*. If the learner at the head of the waitlist is no longer eligible (for example, their prerequisite was revoked while they waited):
- they are **removed** from the waitlist, with the removal recorded (`GET /offering` → `removals`);
- the **next** learner is considered for the same seat.

A removed learner may request again later and joins the **back** of the queue. A waitlisted learner who has become ineligible keeps their place until they reach the head, and gets a warning if they re-send an enroll request.

All assumptions (A1–A8), with the reasoning behind each, are in [`docs/DESIGN.md`](docs/DESIGN.md) §4 and §8.

## API

| Method and path | Purpose | Status codes |
|---|---|---|
| `GET /offering` | Snapshot: seats, ordered waitlist, removals | 200 |
| `PUT /learners/{id}` `{"completed_courses": ["CS101"]}` | Create or replace a learner's record (stand-in for an academic-records system) | 200 · 422 |
| `POST /offering/enrollments` `{"learner_id": "L1"}` | Enroll, or waitlist if full | 201 new · 200 duplicate · 404 unknown · 409 prerequisites · 422 |
| `DELETE /offering/enrollments/{id}` | Drop (promotes), or leave the waitlist | 200 · 404 · 409 not enrolled · 422 |

Every response, including every error (422, 404/405, 503, 500), has **one JSON shape**:

```json
{"outcome": "dropped", "changed": true, "learner_id": "L1", "status": "none",
 "promoted": "L5", "removed_from_waitlist": [{"learner_id": "L4", "reason": "prerequisites_not_met",
 "missing_prerequisites": ["CS101"]}], "message": "L1 dropped from CS201. L4 removed from waitlist (missing CS101). L5 promoted.", "...": "..."}
```

A full live-server walkthrough is in [`docs/evidence/demo-transcript.txt`](docs/evidence/demo-transcript.txt).

## Where each deliverable is

| Deliverable in the brief | Location |
|---|---|
| Runnable code for the scoped feature | [`src/waitlist/`](src/waitlist/) (run instructions above) |
| Focused automated tests | [`tests/`](tests/): 128 tests (see below) |
| Design specification | [`docs/DESIGN.md`](docs/DESIGN.md): boundary, data and API, invariants, promotion rule, concurrency and persistence, error handling, assumptions, tradeoffs, AC→test map |
| AI prompt and use record | [`docs/AI_USAGE_LOG.md`](docs/AI_USAGE_LOG.md): one entry per AI-assisted activity, with verbatim prompts, accept/edit/reject decisions and verification evidence. Also [`docs/PLAN.md`](docs/PLAN.md), the approved plan |
| Setup and run instructions, test commands | This README |
| Limitations and follow-up risks | [Below](#limitations-and-follow-up-risks) |

## Acceptance criteria → evidence

| AC | Evidence (test counts are what `uv run pytest -k acN` selects; full map in DESIGN §10) |
|---|---|
| 1. Enroll with capacity + prerequisite | 7 tests (`-k ac1`): domain rules plus the API's 201/409 responses |
| 2. Waitlist once; no duplicate records | 7 tests (`-k ac2`), plus the concurrent duplicate-enroll races |
| 3. Drop promotes earliest eligible | 4 tests (`-k ac3`), plus the promotion oracle in the random model test |
| 4. Ineligible never enrolled or promoted; policy consistent | 10 tests (`-k ac4`): head removed, consecutive heads, all-ineligible queue, no early removal, no reconsideration, rejoin at back, warning |
| 5. Invalid or duplicate drops leave state intact | 41 tests (`-k ac5`); every rejection asserts the snapshot is unchanged; plus rollback and error-handling tests |
| 6. Coverage + concurrency | All of the above; `tests/test_concurrency.py` (6 races, including through FastAPI's threadpool); 20,000 random operations against a reference model |
| 7. AI use recorded | [`docs/AI_USAGE_LOG.md`](docs/AI_USAGE_LOG.md) |

## Project structure

```
src/waitlist/
  domain/          business rules: pure Python, no I/O, no locks, no HTTP
    roster.py        Roster: every enroll/drop/promotion rule (the heart of the slice)
    models.py        immutable value types, validation
    errors.py        exception hierarchy
  application/     use cases
    service.py       EnrollmentService: one transaction per request
    ports.py         interfaces: RosterRepository (transactions), LearnerDirectory (records)
    errors.py        transient failures (-> 503)
  infrastructure/
    memory.py        in-memory adapters: lock + copy-on-write rollback + invariant guard
  api/             HTTP translation only: schemas, routes, one outcome→status table, error handlers
  main.py          composition root; exposes the ASGI app
tests/             128 tests (unit, API contract, errors, transactions, concurrency, model-based, architecture)
scripts/           check.sh (all gates) · demo.sh (live walkthrough) · mutation_check.py
docs/              DESIGN.md · AI_USAGE_LOG.md · PLAN.md · evidence/ (live transcript, server log)
```

Dependencies point **inward only** (api/infrastructure → application → domain). `tests/test_architecture.py` enforces this by parsing every import.

## Why this much structure?

The business rules the brief asks for live in **one file, `domain/roster.py`** (about 200 lines of code). Everything else was added deliberately, because good architecture, coding standards and thorough error handling were explicit goals (AI log entries 11 and 13). Each piece earns its place:

| Piece | Why it exists |
|---|---|
| Layers + ports | A database could replace the in-memory store without touching the rules, and the rules can be tested on their own |
| Copy-on-write transactions | A failure halfway through a drop cannot leave a learner removed with nobody promoted (AC5) |
| Invariant check before commit | A bug can never *save* an overbooked or inconsistent roster, much like a database CHECK constraint |
| Lock timeout → 503 | A stuck transaction cannot hang every other request |
| One response shape for every error | Clients parse one format; no internal details leak |
| Architecture test + mutation check | They keep the layer boundaries and the strength of the tests honest as the code changes |

The independent reviewer rated this as heavier than a "proportionate" 7–8 h slice, and that is a fair tradeoff to question. The easiest things to trim would be the `Retry-After` header, the unified 404/405 bodies and the architecture test. None of them affects the business rules.

## How it was verified

- **Tests written first** for the domain service, the HTTP layer and the review fixes: the AI log records each red-then-green run. Tests are named after the acceptance criteria.
- **Invariants after every operation:** a test proxy asserts all six invariants (DESIGN §5) after each call. It uses its *own* record of learner courses, not the service's.
- **Model-based random testing:** 200 seeds × 100 random operations, each compared with an independent model of the spec's decision tables, including *who must be removed and who must be promoted*.
- **Concurrency:** threads are released together by a barrier, and a test-only pause sits between decision and commit. With the lock removed, **all 6 race tests fail on every run**; without the pause, detection was luck-dependent.
- **Mutation check:** 16 deliberate bugs (rules, rollback, lock, invariant guard, layer rule, error handlers, one regression per reviewer finding). **All 16 are caught.**
- **Static analysis:** `mypy --strict` and ruff with about 20 rule families, including Google-style docstrings on every public item.
- **Live server:** [`demo-transcript.txt`](docs/evidence/demo-transcript.txt) and [`server-log.txt`](docs/evidence/server-log.txt).
- **Independent review:** a candidate review, plus a fresh-context AI reviewer with no access to the authoring session. It found no business-rule bugs and 8 smaller issues. 7 were fixed and 1 is addressed in this README (AI log entry 15).

## Limitations and follow-up risks

| Area | Limitation or risk | Follow-up |
|---|---|---|
| Persistence | In-memory only; all state is lost on restart | A database adapter implementing `RosterRepository` |
| Scaling | The lock is per process, so the app **must run as a single worker** (uvicorn's default). Multiple workers or instances would each have their own state | A DB transaction with a row lock on the offering (`SELECT … FOR UPDATE`) |
| Security | No authentication or authorisation: any caller can drop any learner or edit learner records | An identity provider, and a records endpoint restricted to the registrar |
| Records lookups | Promotion reads waitlist heads' records *inside* the offering lock (needed so eligibility is judged when the seat opens). A slow real records system would lengthen the lock hold | An adapter-level timeout (→ 503), or prefetching head records |
| Policy | A revoked learner keeps their queue place until they reach the head (by design); enrolled learners are never re-checked (A5) | Eager removal or de-enrollment would be a product decision |
| Promotion | Immediate: no "seat offered, accept within N hours" window, and no notifications to promoted or removed learners | An offer/acceptance state and a notification hook |
| Capacity | Fixed for the life of the offering | Raising capacity would need to trigger promotion |
| Growth | The removal audit grows without bound; it is copied on each transaction and returned in full by `GET /offering` | Pagination, or moving the audit to an event log |
| Input size | Fields are bounded (IDs ≤ 64 chars, ≤ 100 courses), but there is no global request-body limit | Enforce at a reverse proxy |
| Scope | One offering only, per the brief | `/offerings/{id}/…` with one roster per offering |

## AI assistance

This project was built with **Claude Code** as an engineering assistant. It was used for planning, clarifying questions, library research, code, tests, documentation and review. The AI wrote most of the code and documents. For every policy and design decision, it proposed options with a recommendation, and the candidate chose; the choices are recorded verbatim. The candidate reviewed each milestone before it was committed. Plan v1 was **rejected** and revised, and an independent fresh-context review was commissioned and its findings triaged. Prompts are quoted verbatim in [`docs/AI_USAGE_LOG.md`](docs/AI_USAGE_LOG.md), together with what was accepted, edited or rejected and how each change was verified. No credentials or personal data were included in prompts.
