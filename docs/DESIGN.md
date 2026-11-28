# Design Specification: Course Waitlist Slice

Status: revised after the architecture review (AI log entry 11). Test traceability (§10) is updated as tests land.

## 1. Purpose and scope

The service handles **one course offering**: enrolling learners, dropping them, and promoting waitlisted learners first-in, first-out when a seat opens. No starter project was supplied, so it follows the brief's fallback: **a small HTTP service with an in-memory store**.

| In scope | Out of scope (per brief) |
|---|---|
| Enroll, waitlist, drop, leave waitlist, FIFO promotion | Frontend, course catalog, payments, identity integration |
| Prerequisite eligibility at enroll and at promotion | Multi-term or multi-offering registration |
| Minimal learner-record endpoint so eligibility can change | Persistence or a database, deployment |
| Thread-safe state for concurrent requests | Configurable policy engine |

## 2. Architecture and service boundary

A light **ports and adapters** (layered) structure. Dependencies point **inward only**, and `tests/test_architecture.py` enforces this by parsing every module's imports.

```
                    ┌─────────────────────────────────────────────────────────┐
 HTTP client ──▶    │ api/          FastAPI: schemas, routes, error mapping   │
                    └──────────────────────────┬──────────────────────────────┘
                                               ▼ calls
                    ┌─────────────────────────────────────────────────────────┐
                    │ application/  EnrollmentService (use cases)             │
                    │               ports.py: RosterRepository, LearnerDirectory
                    └──────────────────────────┬──────────────────────────────┘
                                               ▼ delegates decisions to
                    ┌─────────────────────────────────────────────────────────┐
                    │ domain/       Roster (ALL rules), value types, errors   │  pure: no I/O,
                    └─────────────────────────────────────────────────────────┘  no locks, no HTTP
                                               ▲ implements ports (uses domain)
                    ┌─────────────────────────────────────────────────────────┐
                    │ infrastructure/ InMemoryRosterRepository (lock +        │
                    │                 copy-on-write), InMemoryLearnerDirectory│
                    └─────────────────────────────────────────────────────────┘
  main.py: composition root, the only module that names concrete adapters
```

| Layer | Module(s) | Responsibility | May depend on |
|---|---|---|---|
| Domain | `domain/models.py`, `domain/roster.py`, `domain/errors.py` | Value types, validation, `InvalidInputError`; the `Roster` aggregate with every enroll, drop and promotion rule | nothing (stdlib only, no `threading`) |
| Application | `application/service.py`, `application/ports.py`, `application/errors.py` | One use case per method: validate input → open **one** transaction → look up learner records → delegate to `Roster` → return its `Result` | domain |
| Infrastructure | `infrastructure/memory.py` | Adapters for the ports: storage, locking, rollback | domain; application ports and errors (never the use cases) |
| API | `api/schemas.py`, `api/routes.py`, `api/errors.py`, `api/app.py` | HTTP ↔ use-case translation only: request/response models (separate from domain types), thin sync endpoints, one outcome→status table, unified error handlers; `create_app(service)` factory | application, domain |
| Composition | `main.py` | Builds `Offering` + adapters + service + ASGI `app` (`uvicorn waitlist.main:app`) | everything |

- **The boundary that matters is `EnrollmentService`.** Callers can only change state through its use cases, and each one is a single atomic transaction. The domain `Roster` makes every decision, so no layer can bypass an invariant.
- **Ports keep storage swappable.** A database adapter would implement `RosterRepository.transaction()` as a DB transaction that locks the offering row. Nothing in the domain or application layers would change.
- **Learner records** sit behind the `LearnerDirectory` port. They stand in for an external academic-records system, and `PUT /learners/{id}` exists so eligibility can be set and changed. Because they are behind a port, tests can substitute a failing records system (`tests/test_transactions.py`).
- `build_service(offering)` in `main.py` creates a fresh, isolated service. Tests use it, and the HTTP app is built around one.

## 3. Data model

```
Offering (immutable)       offering_id="CS201-DEMO", course_code="CS201", capacity=3 (≥1), prerequisites={"CS101"}
Learner record             learner_id → frozenset of completed course codes
Enrollment state           _enrolled : ordered set of learner_ids holding a seat
                           _waitlist : ordered set of learner_ids, FIFO (head = earliest)
Audit                      _removals : list of WaitlistRemoval(learner_id, reason, missing_prerequisites)
```

- Ordered sets are Python `dict[str, None]`. They give insertion order, O(1) membership tests and O(1) removal from any position. That last one is needed when a waitlisted learner leaves.
- A learner has **at most one active record**: enrolled, waitlisted, or neither. Learner IDs are case-sensitive. Course codes are normalised (trimmed, upper-cased) wherever they enter the system.

## 4. Rules

### 4.1 Prerequisite rule (assumption A1)
A learner is **eligible** if and only if their completed courses include **every** course in the offering's prerequisite set. An empty prerequisite set means everyone is eligible.

Eligibility is evaluated:
- at **enroll** time, for both a seat and a waitlist place;
- at **promotion** time, when the learner is at the head of the waitlist and a seat has opened.

### 4.2 Enroll: fixed check order
| # | Condition | Outcome | State change |
|---|---|---|---|
| 1 | Learner unknown (checked in the application layer) | `unknown_learner` | none |
| 2 | Already enrolled | `already_enrolled` (idempotent) | none |
| 3 | Already waitlisted | `already_waitlisted` with current position, plus `missing_prerequisites` as a warning if they have become ineligible | none |
| 4 | Prerequisites missing | `prerequisites_not_met` with the missing courses | none (also when full, so an ineligible learner never joins the waitlist) |
| 5 | Seat free | `enrolled` | added to `_enrolled` |
| 6 | Course full | `waitlisted` with 1-based position | appended to the waitlist tail |

Duplicate checks (2 and 3) run before the eligibility check (4). A repeat request is therefore always answered with the learner's existing state and never changes it.

### 4.3 Drop
| Condition | Outcome | State change |
|---|---|---|
| Learner unknown (application layer) | `unknown_learner` | none |
| Enrolled | `dropped`, plus `promoted` and `removed_from_waitlist` | seat freed, then promotion runs |
| Waitlisted | `left_waitlist` (assumption A4) | removed from the waitlist; no seat opened, so no promotion |
| Neither (includes a repeated drop) | `not_enrolled` | none |

### 4.4 Waitlist promotion and the ineligible-learner policy
**Policy: skip and remove (assumption A2).** When a seat opens:

```
while seats_available > 0 and waitlist not empty:
    head = pop waitlist head
    if head is missing prerequisites:
        record WaitlistRemoval(head, "prerequisites_not_met", missing)   # skipped AND removed
        continue
    enroll head                                                           # promoted
```

- `_promote()` is the **only** code path that moves a learner from the waitlist to a seat.
- A removed learner is never reconsidered automatically. If they become eligible later, they may re-request and join at the **back** of the queue (assumption A3).
- Eligibility is checked **when a seat opens and the learner is at the head of the waitlist**, not eagerly when their record changes. A learner whose prerequisite is revoked keeps their place until a seat opens and they are at the head. If they re-send an enroll request meanwhile, they get the warning described in 4.2, row 3.
- Each drop frees exactly one seat, so at most one learner is promoted per drop, and `Result.promoted` reports that single learner.

Why skip and remove rather than skip and retain? Removal keeps the queue free of entries that block nobody but must be re-scanned on every promotion. It makes "who is next" a pure function of queue order, and keeps the rule easy to state and test. Retention would also need a rule for when a retained learner is reconsidered.

## 5. Invariants

These hold after every operation and are asserted by the tests after every step:

| ID | Invariant |
|---|---|
| I1 | `len(enrolled) ≤ capacity` |
| I2 | `enrolled ∩ waitlist = ∅` (one active record per learner) |
| I3 | No duplicate entries in `enrolled` or `waitlist` |
| I4 | `waitlist` non-empty ⇒ `len(enrolled) == capacity` (no idle seat while someone waits) |
| I5 | Every learner admitted to a seat was eligible at the moment of admission |
| I6 | Waitlist order is FIFO: remaining entries keep their relative order, and new entries go to the tail |

I4 holds because a learner joins the waitlist only when the course is full, and every seat-freeing operation (a drop) immediately runs promotion until the seat is filled or the waitlist is empty.

## 6. API design

| Method and path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /offering` | Snapshot: offering, `enrolled[]`, `waitlist[]` (ordered), `seats_available`, `removals[]` | 200 | n/a |
| `PUT /learners/{learner_id}` body `{"completed_courses": [...]}` | Create or replace a learner's completed courses | 200 | 422 |
| `POST /offering/enrollments` body `{"learner_id": "..."}` | Enroll, or waitlist if full | 201 `enrolled` / `waitlisted`; 200 `already_enrolled` / `already_waitlisted` | 404 `unknown_learner`; 409 `prerequisites_not_met`; 422 `invalid_request` |
| `DELETE /offering/enrollments/{learner_id}` | Drop, or leave the waitlist | 200 `dropped` / `left_waitlist` | 404 `unknown_learner`; 409 `not_enrolled`; 422 `invalid_request` |

**Result body** (the enrollment endpoints and all error responses use it):
```json
{
  "outcome": "dropped",
  "changed": true,
  "learner_id": "L1",
  "status": "none",
  "waitlist_position": null,
  "promoted": "L5",
  "removed_from_waitlist": [{"learner_id": "L4", "reason": "prerequisites_not_met", "missing_prerequisites": ["CS101"]}],
  "missing_prerequisites": [],
  "message": "L1 dropped; L4 removed from waitlist (missing CS101); L5 promoted."
}
```
- `status` is the learner's state *after* the request: `enrolled`, `waitlisted` or `none`. `changed` says whether the request altered any state.
- **Status-code rationale:**
  - 201 means a new record was created.
  - 200 for a duplicate makes retries safe (idempotent).
  - 409 means the request is well-formed but conflicts with a business rule or the current state.
  - 404 means the learner doesn't exist.
  - 422 means the input is malformed. A custom handler replaces FastAPI's default `{"detail": ...}` with the same body shape (`outcome: "invalid_request"`, plus `errors[]`), so clients see one consistent format.
- A repeated `DELETE` returns 409 but changes nothing. Idempotency (RFC 9110) concerns server state, not identical status codes.
- **Validation:** learner IDs and course codes must match `^[A-Za-z0-9_-]{1,64}$`. `completed_courses` holds at most 100 items. Unknown JSON fields are rejected (`extra="forbid"`).
- **Where it lives:** the outcome → status mapping is a single table, `STATUS_BY_OUTCOME` in `api/errors.py`. A test asserts that every domain `Outcome` has an entry, so adding an outcome without a status fails CI. Request/response models live in `api/schemas.py` and are deliberately separate from the domain types.
- **Every** error (validation, transient failure, unknown route, wrong method, or an unexpected bug) uses the same body. See §7a.
- Interactive OpenAPI docs are served at `/docs` (schema at `/openapi.json`).
- The path uses `/offering` (singular) because the slice covers exactly one offering. Extending it would mean `/offerings/{offering_id}/...` with one service instance or lock per offering.

## 7. Concurrency and persistence

- **Persistence:** in memory, for the lifetime of the process, as the brief allows. State is lost on restart.
- **Unit of work:** every use case runs inside exactly one `RosterRepository.transaction()`. The port's contract promises **isolation** (no concurrent transaction on the offering) and **atomicity** (commit on normal exit, full rollback if the block raises).
- **In-memory implementation** (`InMemoryRosterRepository`):
  - *Isolation:* one `threading.Lock` per roster is held for the whole transaction. The full check-then-act sequence (duplicate? eligible? seat free? write) can therefore never interleave with another request, and two requests can never both see "one seat left".
  - *Atomicity, by copy-on-write:* the transaction works on `Roster.copy()`, which replaces the committed roster only on success. If the learner-records lookup fails halfway through a promotion, the drop is rolled back entirely (`tests/test_transactions.py`).
  - *Lock-free reads:* a committed roster is never mutated again, because transactions work on copies and commit is an atomic reference swap. Snapshots therefore need no lock: readers never wait for writers and never see a half-applied operation.
- **Real concurrency:** the endpoints are synchronous `def` functions, so FastAPI runs them in a threadpool and requests really do execute at the same time.
- **Records lookups and the lock:** the requester's record is looked up **before** the transaction, so a slow external records system never holds the offering lock. A record changed in between is treated as having changed just after the request. Drop needs no requester lookup at all; records are consulted afterwards only to tell 404 from 409. The one lookup inside the transaction is for waitlist heads during promotion, because eligibility must be judged at the moment the seat opens. A real adapter would bound that call with its own timeout.
- **Lock ordering:** the learner directory has its own short-lived lock and never takes the roster lock, so the two cannot deadlock.
- **Cost:** copy-on-write copies the roster once per operation, O(capacity + waitlist + removals). That is negligible for one offering. A DB adapter would use row locks instead.
- **Deployment constraint:** state and lock live in one process, so the app must run with a **single worker** (uvicorn's default). A production version would move state to a database and use a transaction with row locking (e.g. `SELECT … FOR UPDATE` on the offering row) or an atomic conditional update on the seat count.

## 7a. Error handling

Expected business outcomes (full course, duplicate request, missing prerequisite) are **returned as `Result` values, never raised**. Exceptions are reserved for malformed input, transient failures and bugs:

```
WaitlistError                          (domain/errors.py: base for everything we raise)
├── InvalidInputError (ValueError)     malformed ID, course code, offering config
├── InvariantViolationError            a bug would break I1–I4; refused before commit
└── ServiceUnavailableError            (application/errors.py: transient, retry)
    ├── DependencyUnavailableError     learner-records system failed
    └── TransactionTimeoutError        offering lock not acquired in time
```

| Failure | Where it is caught | HTTP response | State |
|---|---|---|---|
| Malformed body, path or ID; unknown field; bad JSON | FastAPI validation and `InvalidInputError` handler | 422 `invalid_request` with `errors[]`: the location names the exact field or list item (e.g. `body.completed_courses.3`), and the message states the rule. **The rejected value is never echoed** | unchanged; no transaction is opened |
| Learner-records system down | adapter raises `DependencyUnavailableError` | 503 `service_unavailable` + `Retry-After: 1`, with a generic message. The exception detail (which may name internal hosts or other learners) goes to the log only | rolled back (copy-on-write). An *enrolled* learner can still drop, because drop needs no requester lookup |
| Lock held too long (a stuck transaction) | `lock.acquire(timeout=5s)` raises `TransactionTimeoutError` | 503 + `Retry-After` | unchanged; the request never hangs, and reads keep working (lock-free) |
| A bug would corrupt state (e.g. overbooking) | repository checks `Roster.invariant_violations()` before commit | 500 `internal_error`, logged at ERROR | **refused**: never saved |
| Any other unexpected exception | catch-all handler | 500 `internal_error`, traceback logged, **no internal details in the body**, `changed: null` (unknowable in general) | rolled back if raised inside the transaction |
| Unknown route / wrong method | Starlette `HTTPException` handler | 404 `not_found` / 405 `method_not_allowed` (+ `Allow` header) | n/a |
| App built without a service (wiring bug) | `get_service` raises `TypeError` | 500 `internal_error` | n/a |

- **Adapters translate their own I/O errors** into `DependencyUnavailableError`. The application layer never catches broad exceptions, so a real bug is never disguised as "unavailable".
- **Logging:** every use-case outcome is logged at INFO *after* commit, so logs never describe a rolled-back change. Removals from the waitlist are logged too. 503s are logged at WARNING, and 500s at ERROR with a traceback. Logs use lazy `%s` formatting. They contain learner IDs, a course *count* when a record is saved, and the offering's own missing prerequisites when a removal happens. They never contain a learner's completed courses or any rejected input. A sample server log is in `docs/evidence/server-log.txt`.

## 8. Assumptions

| ID | Assumption |
|---|---|
| A1 | Prerequisite = all required course codes completed. It is checked at enroll and again at promotion. |
| A2 | An ineligible learner at the head of the waitlist is **skipped and removed**, with the removal recorded. Checked only when they reach the front. |
| A3 | "Enroll only once" means no two active records at once. A dropped or removed learner may re-request as a new request: seat if free, otherwise back of the queue. |
| A4 | Drop on a waitlisted learner removes them from the waitlist (`left_waitlist`). No seat opens, so no promotion. |
| A5 | An enrolled learner whose prerequisite is later revoked **stays enrolled**. Retroactive de-enrollment is out of scope. |
| A6 | Capacity is fixed for the life of the offering and is at least 1. |
| A7 | Promotion is immediate: no seat offer or acceptance window, and no notification. |
| A8 | Learners must exist (`PUT /learners/{id}`) before enrolling; unknown learners get 404. |

## 9. Key tradeoffs

| Decision | Chosen | Alternative considered | Why |
|---|---|---|---|
| Ineligible-at-front policy | Skip and remove | Skip and retain; block the seat | Simple and deterministic; seats are never left idle; no stale entries to re-scan |
| When eligibility is re-checked | When the learner reaches the front | Eagerly, when the learner record changes | Matches the brief's "when an ineligible learner reaches the front"; one place where removal happens |
| Duplicate enroll response | 200, idempotent | 409 | Safe client retries; still clearly signalled by `outcome` and `changed=false` |
| Concurrency control | One lock per roster, held for the whole transaction | Per-learner locks; optimistic versioning | Capacity is a shared resource, so every write touches it; one lock is simplest and correct at this scale |
| Architecture | Light ports and adapters (4 layers, ~10 modules) | Flat module; full hexagonal/DDD with events and a DI container | Shows clearly where a database would plug in, keeps the rules pure and unit-testable, and enables rollback. Heavier patterns would be disproportionate for a single bounded slice |
| Atomicity | Copy-on-write per transaction | Mutate in place (no rollback) | A failure halfway through a drop must not leave a learner removed without promotion (AC5) |
| Store | In-memory dicts | SQLite | The brief says not to add a database without a starter; dicts keep the focus on the rules |

## 10. Acceptance criteria → tests

Completed in Milestones 3–5 with the final test names.

Every service test runs through `InvariantCheckingService` (`tests/conftest.py`). After **every** call it asserts I1–I6. It checks I5 against its own record of completed courses, so it doesn't trust the service's view. It also asserts that a `changed=False` result left the snapshot unchanged.

| AC | Covered by (`tests/test_service.py` unless noted) |
|---|---|
| AC1 capacity + prerequisite | `test_ac1_enrolls_when_seat_available`, `test_ac1_rejects_missing_prerequisite_even_with_seats_available`, `test_ac1_every_prerequisite_is_required`, `test_ac1_no_prerequisites_means_everyone_is_eligible`, `test_ac1_course_codes_are_normalised` |
| AC2 waitlist once, no duplicates | `test_ac2_full_course_waitlists_eligible_learners_in_arrival_order`, `test_ac2_duplicate_enroll_when_enrolled_is_idempotent`, `test_ac2_duplicate_enroll_when_waitlisted_keeps_position`, `test_ac2_reported_position_reflects_queue_movement` |
| AC3 drop promotes earliest eligible | `test_ac3_drop_opens_seat_and_promotes_earliest_waitlisted`, `test_ac3_fifo_order_across_multiple_drops`, `test_ac3_drop_with_empty_waitlist_leaves_seat_open`; promotion oracle in `tests/test_invariants_random.py` |
| AC4 ineligible not enrolled or promoted, policy consistent | `test_ac4_full_course_rejects_ineligible_learner_without_waitlisting`, `test_ac4_ineligible_head_is_removed_and_next_eligible_promoted`, `test_ac4_consecutive_ineligible_heads_are_all_skipped_in_order`, `test_ac4_all_ineligible_waitlist_leaves_seat_open_and_waitlist_empty`, `test_ac4_ineligible_learner_behind_eligible_head_is_not_removed_early`, `test_ac4_removed_learner_is_not_reconsidered_on_a_later_drop`, `test_ac4_removed_learner_rejoins_at_back_once_eligible`, `test_ac4_revoked_waitlisted_learner_is_warned_on_repeat_request`, `test_ac4_enrolled_learner_keeps_seat_when_prerequisite_revoked` |
| AC5 invalid or duplicate drops, no corruption | `test_ac5_repeated_drop_returns_not_enrolled_and_changes_nothing`, `test_ac5_drop_of_registered_learner_who_never_enrolled`, `test_ac5_unknown_learner_is_reported_without_state_change`, `test_ac5_drop_of_waitlisted_learner_leaves_waitlist_without_promotion`, `test_ac5_malformed_learner_id_is_rejected_without_state_change` (16 cases), `test_ac5_malformed_learner_record_is_rejected` |
| Assumptions A3, A6, data integrity | `test_reenroll_after_drop_*`, `test_rejoining_after_leaving_waitlist_goes_to_back`, `test_offering_rejects_*`, `test_snapshot_and_stored_records_cannot_be_mutated_from_outside` |
| AC5 atomicity (rollback) | `tests/test_transactions.py::test_ac5_failure_during_promotion_rolls_back_the_whole_drop`, `test_service_recovers_after_a_rolled_back_failure` |
| HTTP contract (all ACs via API) | `tests/test_api.py`: one test per status code and outcome; `test_ac5_malformed_enroll_request_returns_unified_422_without_state_change` (8 malformed bodies); `test_ac5_malformed_learner_id_in_path_returns_422`; `test_every_domain_outcome_maps_to_an_http_status`; `test_end_to_end_readme_scenario`; live-server transcript in `docs/evidence/demo-transcript.txt` |
| Error handling (§7a) | `tests/test_error_handling.py`: 503 + Retry-After with rollback when records are down; 503 on lock timeout; generic 500 that is logged and leaks nothing; unified 404 and 405; null courses 422; missing service 500. `tests/test_transactions.py`: invariant guard refuses commit, bounded lock wait, malformed course collections |
| Review fixes (AI log entry 15) | `tests/test_transactions.py`: `test_rollback_after_a_partial_promotion_discards_the_recorded_removal`, `test_enrolled_learner_can_drop_while_records_system_is_down_for_them`, `test_enrolled_learner_whose_record_vanished_can_still_drop`, `test_slow_requester_lookup_does_not_hold_the_offering_lock`. `tests/test_error_handling.py`: `test_422_states_the_rule_without_echoing_input`, `test_lock_timeout_returns_503_while_reads_keep_working`, and the 503 no-leak assertions |
| Architecture (layer rule) | `tests/test_architecture.py::test_layer_respects_dependency_rule[*]`, `test_no_relative_imports_hide_dependencies` |
| AC6 test coverage + concurrency | All of the above, plus:<br>• `tests/test_concurrency.py`: 50 racing enrolls on capacity 5; 20 racing duplicate enrolls (seat and waitlist); 20 racing drops of one learner give exactly one promotion; mixed enrolls and drops; 30 racing HTTP requests through FastAPI's real threadpool. Threads start together via a `Barrier`, and a test-only 1 ms pause inside each transaction makes a missing lock fail deterministically.<br>• `tests/test_invariants_random.py`: 200 seeds × 100 random operations, each compared with an independent reference model of DESIGN §4.2–4.4, including a promotion oracle (expected removals and expected promotee). Failures report `seed=… step=…` for replay. |
| AC7 AI use recorded | `docs/AI_USAGE_LOG.md` |

Limitations and follow-up risks are summarised in the README.

## 11. Engineering standards

| Standard | How it is enforced |
|---|---|
| Static typing | `mypy --strict` (with the pydantic plugin) over `src/`; zero errors |
| Python versions | `requires-python >= 3.12`, verified: the full suite and mypy pass on 3.12, 3.13 and 3.14 |
| Lint and style | ruff, 20 rule families: pycodestyle, pyflakes, bugbear, naming, **Google-style docstrings on every public module, class and function**, pytest style, pylint subset, bandit security, no blind `except`, exception and logging hygiene, no `print`, no commented-out code |
| Formatting | `ruff format`, 100-column lines |
| Immutability | frozen dataclasses with `slots`; `kw_only` for the many-field `Result` and `Snapshot`; tuples and frozensets everywhere a value leaves the domain |
| Named constants | no magic numbers in source (`MAX_COMPLETED_COURSES`, `DEFAULT_LOCK_TIMEOUT_SECONDS`, `RETRY_AFTER_SECONDS`, …) |
| Comments | short, and only where the *why* is not obvious from the code (ordered-set dicts, check order, copy-on-write commit, rollback path) |
| Architecture | `tests/test_architecture.py` enforces the layer dependency rule |
| Test strength | `scripts/mutation_check.py` injects 16 deliberate bugs (rules, rollback, **lock removal**, invariant guard, layer rule, status mapping, error handlers, plus a regression for each fresh-reviewer finding); all must be caught |
| One command | `./scripts/check.sh` runs ruff, format check, mypy and pytest (`--mutation` adds the mutation check) |
