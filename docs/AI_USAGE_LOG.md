# AI Prompt and Use Record

**Assistant:** Claude Code (Anthropic), model Claude Opus 5.5, used interactively in the terminal in this repository.
**How it was used:** reading the brief, asking clarifying questions, researching libraries, planning, reviewing the plan, drafting code, tests and docs. Every AI-produced change is reviewed by the candidate at a milestone gate before it is committed.
**Data hygiene:** prompts contain no credentials, secrets or personal data. One AI-side privacy action is recorded in entry 8. The only external data the AI touched was public package metadata from PyPI.

Prompts are quoted **verbatim**, including typos. Multiple-choice answers are shown as *question → chosen option*.

Candidate review notes were drafted with AI assistance from the session record, then reviewed and edited by me.

## Summary

| # | Date | Activity | Decision | Informed |
|---|---|---|---|---|
| 1 | 2026-11-27 | Read and summarise the brief | Accepted | Overall approach; flagged missing starter and rubric |
| 2 | 2026-11-27 | Clarify the "fallback" line in the brief | Accepted | Service with in-memory store, no frontend |
| 3 | 2026-11-28 | Kick-off clarifying questions (stack, interface, policy, prerequisite model) | Accepted (candidate chose) | DESIGN §4, §8 (A1, A2) |
| 4 | 2026-11-28 | Library compatibility research on Python 3.14 | Accepted after verification | `pyproject.toml` (`httpx2`), pytest `filterwarnings = error` |
| 5 | 2026-11-28 | Follow-up design questions (re-enroll, leave waitlist, duplicates, git) | Accepted (candidate chose) | DESIGN §4.2–4.3, §6, A3, A4 |
| 6 | 2026-11-28 | Implementation plan v1 | **Rejected for revision** by candidate | n/a |
| 7 | 2026-11-28 | Second, detailed plan review → plan v2 | Edited and accepted | `docs/PLAN.md`; test strategy |
| 8 | 2026-11-28 | Milestone 1: project scaffold | Accepted | `pyproject.toml`, `.gitignore`, `tests/test_smoke.py` (commit `4675d51`) |
| 9 | 2026-11-28 | Milestone 2: design spec draft | Accepted | `docs/DESIGN.md`, `docs/PLAN.md`, this file |
| 10 | 2026-11-28 | Milestone 3: domain service, tests first | Accepted as baseline | `src/waitlist/models.py`, `src/waitlist/service.py`, `tests/conftest.py`, `tests/test_service.py` |
| 11 | 2026-11-28 | Architecture review → ports-and-adapters restructure | Accepted | `src/waitlist/{domain,application,infrastructure}/`, `main.py`, `tests/test_transactions.py`, `tests/test_architecture.py`, DESIGN §2/§7/§9 |
| 12 | 2026-11-28 | Milestone 4: HTTP layer | Edited (see 13) | `src/waitlist/api/`, `main.py`, `tests/test_api.py`, `scripts/demo.sh`, `docs/evidence/demo-transcript.txt` |
| 13 | 2026-11-28 | Coding standards, error handling, comments pass | Accepted | all `src/` modules, `domain/errors.py`, `application/errors.py`, `tests/test_error_handling.py`, `tests/test_transactions.py`, `scripts/check.sh`, `scripts/mutation_check.py`, DESIGN §7a/§11 |
| 14 | 2026-11-28 | Milestone 5: concurrency + model-based random tests | Accepted | `tests/test_concurrency.py`, `tests/test_invariants_random.py`, `tests/conftest.py`, `scripts/mutation_check.py`, DESIGN §10/§11 |
| 15 | 2026-11-28 | Milestone 6: candidate review + fresh-context AI review | 7 findings accepted, 1 redirected to the README | `api/errors.py`, `api/schemas.py`, `domain/models.py`, `application/service.py`, `infrastructure/memory.py`, tests, `scripts/mutation_check.py`, `pyproject.toml`, DESIGN, evidence |
| 16 | 2026-11-28 | Milestone 7: README + fresh-environment verification | Accepted | `README.md`, this file |

---

## Entry 1: Read and summarise the brief
- **Prompt:** "Hey Claude we got an assignment to work on please look into the pdf, give me summary of it for now we will go deep and start tomorrow morning freshly"
- **AI response (summary):**
  - Summarised the objective, the 7 acceptance criteria, the deliverables and the scope limits.
  - Flagged that the folder had **no starter project** (only the PDF).
  - Flagged that the rubric `Course-Registration-Rubric-Score.md` is referenced but **not provided**.
  - Recommended logging AI use **as we go**, because AC7 is graded.
- **Decision:** Accepted.
- **Informed:** decision to use the brief's fallback (entry 2); keeping this log from the start.
- **Verification:** the candidate confirmed the key flag, that no starter project had been provided (entry 2).
- **Candidate review notes:** The summary flagged two gaps, no starter project and no rubric; I followed up and confirmed no starter had been provided.

## Entry 2: Clarify the fallback wording
- **Prompt:** "yes they didn't give starter project, but what about this line did they told anything ? "otherwise use the minimal service or CLI fallback described above""
- **AI response (summary):**
  - Traced "described above" back to the Problem Statement: *"if none is provided, a small service or command-line prototype with an in-memory store is sufficient"*. The same point appears in Candidate Expectations (*"do not build a frontend"*).
  - Noted that the brief leaves language, framework and API shape open, and that the concurrency test becomes optional without a starter.
- **Decision:** Accepted.
- **Informed:** scope: a small service with an in-memory store, no database, no frontend.
- **Verification:** quoted sentences checked against PDF page 1 (Problem Statement) and page 2 (Candidate Expectations).
- **Candidate review notes:** No starter was provided, so I asked what the fallback meant; the answer quoted the exact sentences from the brief.

## Entry 3: Kick-off clarifying questions
- **Prompts:** "Good Morning Claude, Shall we start ?" then "Plan and research first ask me question if you have any Please"
- **AI action:** checked installed runtimes (Python 3.14.7, Node 24, Java 21), then asked four multiple-choice questions, each with a recommendation.
- **Answers:**
  - *Stack* → Python + FastAPI
  - *Interface* → Small HTTP API
  - *Ineligible learner at the front of the waitlist* → **Skip and remove**
  - *Prerequisite model* → Required course set, checked at enroll and at promotion, completions changeable
- **AI reasoning offered for the prerequisite question:** eligibility must be able to change while a learner waits. Otherwise an ineligible learner can never reach the front, and AC4 can't be exercised.
- **Decision:** Accepted. The candidate selected the options.
- **Informed:** DESIGN §4.1, §4.4, assumptions A1 and A2.
- **Verification:** n/a (decisions). Each one is exercised by a named test from Milestone 3.
- **Candidate review notes:** I chose skip-and-remove, the course-set prerequisite rule, Python/FastAPI and a small HTTP API after comparing the trade-offs presented for each option.

## Entry 4: Library compatibility research
- **Prompt:** none separate; part of "Plan and research first".
- **AI action:**
  - Looked up the latest versions on PyPI (fastapi 0.165.0, pydantic 2.14.4, uvicorn 0.54.0, pytest 9.2.0, httpx 0.29.0).
  - Trial-installed them in a throwaway venv on Python 3.14.7 and ran a FastAPI `TestClient` smoke test.
- **Finding (excerpt of real output):**
  `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead.`
  The AI swapped in `httpx2` 2.16.2 and re-ran with `-W error::DeprecationWarning`: it passed with no warning (Starlette 1.10.0).
- **Decision:** Accepted after verification. Uses `httpx2`, not the more familiar `httpx`.
- **Informed:** `pyproject.toml` dev dependencies. Pytest is configured with `filterwarnings = ["error"]` so the problem can't come back silently.
- **Verification:** `tests/test_smoke.py::test_testclient_runs_without_deprecation_warnings` passes with warnings treated as errors (commit `4675d51`).
- **Candidate review notes:** I accepted `httpx2` over the more familiar `httpx` as part of the approved plan; the switch had been proven by a real run with warnings treated as errors, not just suggested.

## Entry 5: Follow-up design questions
- **AI action:** entered plan mode and asked four more multiple-choice questions.
- **Answers:**
  - *Can a dropped or removed learner enroll again?* → Yes, as a fresh request (back of the queue if full)
  - *Can a waitlisted learner use drop to leave?* → Yes (`left_waitlist`, no promotion)
  - *Duplicate enroll response?* → 200 idempotent with `already_*`; repeated drop → 409 `not_enrolled`
  - *Git?* → Local commit per milestone
- **Decision:** Accepted. The candidate selected the options.
- **Informed:** DESIGN §4.2, §4.3, §6, assumptions A3 and A4.
- **Candidate review notes:** I chose the follow-up behaviours (re-enroll as a fresh request after a drop, drop also leaves the waitlist, idempotent duplicates, a commit per milestone), giving every request one documented outcome.

## Entry 6: Implementation plan v1
- **AI response (summary):** a 7-milestone plan covering layout, domain model, API table, invariants I1–I6, a concurrency test, a randomised invariant test and mutation checks.
- **Candidate prompt on review (verbatim):** "once more review the plan in detail and check for any gaps or bugs are there and ask me again"
- **Decision:** **Rejected for revision.** The candidate did not approve v1 and asked for a second, detailed review.
- **Candidate review notes:** I didn't accept plan v1 as written and asked for a line-by-line gap review before any code. It found 10 bugs, two of which would have made the concurrency and random tests give false confidence.

## Entry 7: Second plan review → plan v2
- **AI response (summary):** re-read v1 line by line against the brief and found these **bugs** (each would have produced a wrong or weak result):
  1. **Concurrency test delay in the wrong place.** The delay was in the eligibility check, which runs *before* the capacity check. Removing the lock might then *not* make the test fail, giving false confidence. Fix: a test-only `SlowDict` that sleeps in `__setitem__`, i.e. between check and write.
  2. **Random invariant test blind to the wrong choice.** It could not detect promoting the *wrong* eligible learner, because I1–I6 still hold. Fix: a per-drop **promotion oracle**.
  3. **Enroll check order unspecified.** It was ambiguous what an enrolled learner with a revoked prerequisite gets on a repeat request. Fix: a fixed order with duplicate checks first (DESIGN §4.2).
  4. **Inconsistent error bodies.** FastAPI's default 422 body (`{"detail": ...}`) differs from our result shape, which weakens AC5's "clear results". Fix: a custom validation-error handler.
  5. **Leaking state.** Internal state could leak out of the lock through mutable snapshots or stored inputs. Fix: copies and frozensets.
  6. **Capacity 0 allowed.** That breaks invariant I4. Fix: `capacity ≥ 1` validation.
  7. **Package not importable.** The `src/` layout won't import without a build backend. Fix: `uv init --package`.
  8. **Deadlock risk.** A non-reentrant lock plus `drop` → `_promote`. Fix: only public methods lock.
  9. **Async endpoints would change the concurrency model.** Fix: endpoints are explicitly sync `def`.
  10. **Wording conflict.** "invalid drop → 409" contradicted 404 and 422. Fixed.
- **Gaps added:**
  - Assert the snapshot is unchanged on every rejection.
  - AC → test traceability.
  - `extra="forbid"` on request models.
  - Course-code normalisation.
  - Verify the Python 3.12 claim before making it.
  - Ruff.
  - Removed env-var config (scope).
  - More edge-case tests.
- **Questions asked and answers:**
  - *Repeat enroll by a waitlisted learner who became ineligible?* → `already_waitlisted` plus a `missing_prerequisites` warning
  - *Review gates?* → **After every milestone**
- **Decision:** Edited plan accepted by the candidate (saved as `docs/PLAN.md`).
- **Verification:** fixes 1 and 2 are checked by mutation tests in Milestone 5: remove the lock, use LIFO promotion, skip the re-check at promotion.
- **Candidate review notes:** I approved plan v2 once each bug had a concrete fix, and chose to stop for review after every milestone.

## Entry 8: Milestone 1, scaffold
- **AI action:**
  - `git init`; `uv init --package --name waitlist`.
  - Added fastapi and uvicorn, plus dev dependencies pytest, httpx2 and ruff.
  - Wrote `.gitignore` (ignores `*.pdf`, because the brief is input, not a deliverable).
  - Added pytest and ruff config and a smoke test.
- **AI-side edit:** `uv init` auto-filled `authors` with the candidate's personal email from git config. The AI **removed the email** (kept the name) to keep personal data out of the submission.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Verification:** `uv run pytest -q` → `2 passed`; `ruff check` and `ruff format --check` → clean; `git check-ignore` confirms the PDF is excluded. Commit `4675d51`.
- **Candidate review notes:** I approved the scaffold, including removing my personal email from the project metadata.

## Entry 9: Milestone 2, design specification
- **AI action:**
  - Drafted `docs/DESIGN.md`: boundary, data model, rules and check order, promotion and policy, invariants, API and status-code rationale, concurrency and persistence, assumptions A1–A8, tradeoffs, AC→test map.
  - Saved the approved plan as `docs/PLAN.md` with a provenance note.
  - Created this log.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Verification:** the design is checked against the brief's deliverable list (boundary, data/API, invariants, promotion rule, concurrency and persistence, assumptions and tradeoffs). Each rule will be exercised by named tests in Milestones 3–5.
- **Candidate review notes:** I approved the design spec (assumptions A1–A8 and the fixed enroll check order) before any code was written.

## Entry 10: Milestone 3, domain service (tests first)
- **Prompt:** "commit" (approval of Milestone 2, which per the agreed workflow also starts the next milestone)
- **AI action, in order:**
  1. Wrote `tests/conftest.py`. `InvariantCheckingService` is a test proxy that, after *every* call, asserts invariants I1–I6. It checks I5 using its **own** record of completed courses rather than the service's. It also asserts that `changed=False` results left the snapshot unchanged.
  2. Wrote `tests/test_service.py`: 58 test cases named `test_acN_*` after the acceptance criteria.
  3. **Ran the tests before writing any implementation.** Result: `ModuleNotFoundError: No module named 'waitlist.models'`. This confirms the tests came first.
  4. Wrote `src/waitlist/models.py`: immutable value types and shared validation.
  5. Wrote `src/waitlist/service.py`: the rules, the lock, and `_promote()` as the only path from the waitlist to a seat.
- **AI self-corrections before review:**
  - Changed the test helper `register()` from a `conftest` import (a pytest anti-pattern) to a method on the proxy.
  - Removed an HTTP route mentioned in a service-layer message, because the service must not know about the API.
  - Wrapped one line flagged by ruff E501.
- **Verification:**
  - `uv run pytest -q` → `58 passed`. `ruff check` and `ruff format --check` → clean.
  - **Mutation check.** All tests passed on the first run, which can mean the tests are weak. So the AI injected four bugs one at a time (script restores the original after each) and confirmed the suite catches every one:

    | Mutation | Result |
    |---|---|
    | M1: promotion skips the eligibility re-check | 5 failed (AC4 tests) |
    | M2: promotion LIFO instead of FIFO | 9 failed (AC3 FIFO tests and others) |
    | M3: duplicate-waitlist check removed | 2 failed (`test_ac2_duplicate_enroll_when_waitlisted_keeps_position`, `test_ac4_revoked_waitlisted_learner_is_warned_on_repeat_request`) |
    | M4: capacity off by one (`<` → `<=`) | 16 failed |

    Original restored → `58 passed`.
- **Decision:** Accepted as a working baseline and committed. The candidate then asked for an architecture review (entry 11), so the code was restructured in a separate commit.
- **Candidate review notes:** I accepted the tests-first service as a baseline; the deliberately failing first run and the four injected bugs showed the tests really check behaviour.

## Entry 11: Architecture review → ports-and-adapters restructure
- **Prompt:** "i forgot to mention you that the architecture of this project also to be good, once check"
- **AI response (summary):** reviewed the Milestone 3 code and found 7 architectural weaknesses:
  1. `EnrollmentService` mixed the rules, the storage and the locking.
  2. There was no persistence interface, so a database would have meant rewriting the service.
  3. Learner records were not separated, even though the design calls them an external system.
  4. There was **no rollback**, so a mid-operation failure would leave state partly changed.
  5. The HTTP-only `INVALID_REQUEST` sat in the domain enum.
  6. Validation errors were bare `ValueError`.
  7. There was no single place wiring the components together (composition root).
- **Options offered:** light ports and adapters (recommended); keep flat and tidy up; full hexagonal/DDD (flagged as likely over-engineering for a 7–8 h slice).
- **Answers:**
  - *Architecture?* → **Light ports and adapters**
  - *History?* → **Commit Milestone 3 first, then refactor separately**, so git shows behaviour was preserved
- **AI action:**
  - Committed the baseline (`8b7c1fe`), then restructured with `git mv`, so history follows the code:
    - `domain/roster.py`: pure `Roster` holding every rule, with no lock, I/O or HTTP. Eligibility data is passed in.
    - `application/ports.py`: `RosterRepository` (transaction contract: isolation and atomicity) and `LearnerDirectory`.
    - `application/service.py`: thin use cases, one transaction each.
    - `infrastructure/memory.py`: in-memory adapters; lock for isolation, **copy-on-write for rollback**.
    - `main.py`: composition root.
  - Added `InvalidInputError(ValueError)` and removed `INVALID_REQUEST` from the domain.
  - Added two new kinds of test:
    - `test_transactions.py`: a test double for a failing records system shows a drop that fails during promotion is fully rolled back.
    - `test_architecture.py`: parses imports and enforces the layer rule.
- **Verification:**
  - **The behaviour tests are unchanged.** `git diff 8b7c1fe -- tests/test_service.py tests/conftest.py` shows only import lines and the construction call (`EnrollmentService(offering)` → `build_service(offering)`); no assertion changed. All 58 still pass. With the new tests: `68 passed`, ruff clean.
  - **Mutation checks re-run on the new layout**, plus two new ones:

    | Mutation | Result |
    |---|---|
    | M1: promotion skips the eligibility re-check | 7 failed |
    | M2: LIFO promotion | 11 failed |
    | M3: duplicate-waitlist check removed | 2 failed |
    | M4: capacity off by one | 18 failed |
    | **M5: transaction mutates committed state (no copy-on-write)** | 2 failed (`test_transactions.py`) |
    | **M6: domain imports `threading`** | 1 failed (`test_layer_respects_dependency_rule[domain]`) |

    Originals restored → `68 passed`.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Candidate review notes:** Once the core worked, I raised architecture quality myself. I chose light ports and adapters rather than full hexagonal/DDD, which was flagged as over-engineering for this scope, and kept the refactor as a separate commit so the history shows behaviour was preserved.

## Entry 12: Milestone 4, HTTP layer
- **Prompt:** "commit" (approval of entry 11, which per the agreed workflow also starts the next milestone)
- **AI action:**
  1. **Tests first:** wrote `tests/test_api.py` (31 cases) and removed the scaffold smoke test. Ran them before implementing: collection error, because `waitlist.api` did not exist.
  2. Built the `api/` package following the architecture:
     - `schemas.py`: request/response models, separate from the domain types, with `extra="forbid"` and the shared `ID_PATTERN`.
     - `errors.py`: `STATUS_BY_OUTCOME`, the single status table, plus handlers that turn FastAPI's 422 and the domain's `InvalidInputError` into the unified `ResultBody` (`outcome: "invalid_request"`, `errors[]`).
     - `routes.py`: thin sync `def` endpoints.
     - `app.py`: the `create_app(service)` factory.
  3. Added the ASGI `app` to `main.py`, and added `api` to the architecture test (the API layer may not import infrastructure).
  4. Wrote `scripts/demo.sh` (curl walkthrough) and ran it against a **real uvicorn server**. Transcript saved in `docs/evidence/demo-transcript.txt`.
- **AI self-corrections after reviewing its own output:**
  - The first demo did not show the agreed "revoked learner is warned on a repeat request" behaviour, so step 4b was added and the transcript re-captured.
  - The validation handler used `assert isinstance(...)`, which Python strips under `-O`. Replaced with properly typed handlers.
- **Verification:**
  - `uv run pytest -q` → `99 passed`; ruff clean.
  - Live server transcript, in order: 201 `enrolled` ×3 → 201 `waitlisted` ×2 → 200 `already_waitlisted` → 200 `already_waitlisted` with the `missing_prerequisites` warning after revocation → 200 `dropped` with `removed_from_waitlist: [L4]` and `promoted: L5` → 409 `not_enrolled` → 422 `invalid_request` → final state `enrolled: [L2, L3, L5]`, `waitlist: []`.
  - **API mutation checks:** (A1) mapping the repeated drop to 200 instead of 409 → 2 failed; (A2) removing the `InvalidInputError` handler → 1 failed (the request would have produced a 500). Restored → `99 passed`.
- **Known gap at this point:** unknown routes and wrong methods kept FastAPI's default 404/405 body. This was closed in entry 13.
- **Decision:** Edited. Instead of approving, the candidate asked for a coding-standards and error-handling pass first (entry 13).
- **Candidate review notes:** Instead of approving the HTTP layer straight away, I asked for a coding-standards and error-handling pass first.

## Entry 13: Coding standards, error handling, comments
- **Prompt:** "how is your coding stanadard, you can use good coding standards also and error handling to be also good, that you want handle most of the possible errors and put the comments in code, wherever you think code is hard to understand if not known that to not put too lengthy comments, if needed put them in multiple lines"
- **AI action, measured first:**
  - Added `mypy --strict` and ran ruff with about 20 rule families **before** changing code.
  - **Baseline:** 3 mypy errors; about 40 public classes and functions without docstrings; magic numbers; mixed positional and keyword `Result(...)` calls.
- **Error-handling gaps the AI found:**

  | # | Gap |
  |---|---|
  | E1 | Unexpected exceptions returned a plain-text 500 and were not logged |
  | E2 | A records-system failure returned 500 rather than 503 |
  | E3 | **A lock wait with no timeout could hang a request forever** |
  | E4 | Unknown routes and wrong methods returned a non-unified body |
  | E5 | `completed_courses: null` → `TypeError` → 500 |
  | E6 | Bare `AssertionError` |
  | E7 | **Nothing stopped a bug from committing corrupt state** |
  | E8 | A wiring bug surfaced as an obscure `AttributeError` |
  | E9 | **No logging at all** |
  | E10 | No exception hierarchy |
- **Changes:**
  - **Exception hierarchy:** `WaitlistError` → `InvalidInputError`, `InvariantViolationError`, and `ServiceUnavailableError` (→ `DependencyUnavailableError`, `TransactionTimeoutError`).
  - **Repository:** bounded lock wait (5 s → 503), and an **invariant check before commit**, like a database CHECK constraint (E3, E7).
  - **API:** handlers for 503 + `Retry-After`, 404/405 in the unified shape, and a catch-all 500 that logs the traceback and leaks no internals (E1, E2, E4).
  - **Validation:** `None` and non-iterable courses now give 422 (E5). `InvariantViolationError` replaces `AssertionError` (E6). `get_service` validates the wiring (E8).
  - **Logging:** structured INFO logs written **after commit**, WARNING for 503s, ERROR for 500s (E9, E10).
  - **Standards:** Google-style docstrings on every public item; `Final` named constants; `kw_only` on `Result` and `Snapshot`; `TypeGuard` validators (no casts); short comments only where the *why* is not obvious (ordered-set dicts, check order, rollback path, `fullmatch`, `object.__setattr__` in a frozen dataclass).
  - **Tooling:** `scripts/check.sh` runs every gate in one command. `scripts/mutation_check.py` is a re-runnable version of the deliberate-bug check.
- **AI self-corrections:**
  - A new test first used `pytest.raises(Exception)` plus a check on the exception's name and an import inside a function. Rewritten to `pytest.raises(InvalidInputError)` before running.
  - Lint findings were **fixed, not suppressed**: `_unchanged()` was simplified to satisfy the too-many-arguments rule; `logger.exception` outside an except block became `logger.error(..., exc_info=exc)`; the misconfiguration error became a `TypeError`.
- **Verification:**
  - `./scripts/check.sh` → ruff clean, format clean, **`mypy --strict`: 0 issues in 17 files**, **113 passed**.
  - `scripts/mutation_check.py` → **11/11 deliberate bugs caught**, including the four new ones: invariant guard removed, 503 handler removed, 404/405 handler removed, catch-all 500 handler removed.
  - Live server re-run: demo transcript unchanged in behaviour. `PATCH /offering` returns the unified 405. `docs/evidence/server-log.txt` shows the structured logs, including `removed_from_waitlist learner=L4 reason=prerequisites_not_met`.
- **Candidate prompt:** "commit" (committed together with Milestone 4)
- **Decision:** Accepted.
- **Candidate review notes:** I asked for strong coding standards, thorough error handling and concise comments, and accepted the changes after seeing mypy strict at zero errors and every new error-handling mutation caught.

## Entry 14: Milestone 5, concurrency and model-based random tests
- **Prompt:** "commit" (approval of entries 12–13, which per the agreed workflow also starts the next milestone)
- **AI action:**
  - `tests/test_concurrency.py` (6 tests). All threads start together via a `threading.Barrier`:
    - 50 racing enrolls on capacity 5;
    - 20 racing duplicate enrolls, for a seat and for the waitlist;
    - 20 racing drops of one learner give exactly one promotion;
    - mixed enrolls and drops;
    - 30 racing HTTP requests through FastAPI's real threadpool.
  - **Race widening (the plan v2 fix #1, applied to the new architecture):** a test-only fixture adds a 1 ms pause *after* each `Roster` decision and *before* commit. Without the lock, racing copy-on-write transactions then reliably overwrite each other. No production code was changed for testing.
  - `tests/test_invariants_random.py`: 200 seeds × 100 random operations (enroll, drop, record change). Every result is compared with an **independent reference model** written from the spec's decision tables, including the **promotion oracle** (expected removed learners and expected promotee). This is plan v2 fix #2.
  - Added "transaction lock removed" to `scripts/mutation_check.py`.
- **AI self-corrections:**
  1. **A tautological assertion.** The first draft of the mixed-workload test ended with an assertion of the form `x + n - n`, which could never fail. Caught on self-review **before** the first run and replaced with real accounting: 10 drops each remove one record, 20 enrolls each add one, so exactly the 20 newcomers must remain.
  2. **The HTTP concurrency test survived lock removal.** Running the lock-removal mutation showed it did not use the race-widening fixture. Fixed, and re-verified.
- **Verification:**

  | Check | Result |
  |---|---|
  | Lock removed, with widening | concurrency tests fail on **5/5 runs**; after fix 2, **all 6 fail every run** |
  | Lock removed, **without** widening | only 1–3 of 6 failed, varying per run (luck-dependent), which confirms the widening is necessary |
  | LIFO promotion vs. the random test alone | fails at `seed=0 step=41`. The model catches a wrong promotee that the invariants alone cannot (I1–I6 still hold under LIFO) |
  | `./scripts/check.sh --mutation` | ruff, format, mypy strict clean; **120 passed**; **12/12 mutations caught** |
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Candidate review notes:** I accepted the concurrency tests after seeing that removing the lock makes all six race tests fail on every run.

## Entry 15: Milestone 6, independent review
- **Candidate review:** the AI provided a 7-step reading guide (git history → DESIGN §4/§5/§7a → `roster.py` → service and repository → API errors and routes → test inventory and AC4 tests → run `check.sh --mutation` and the live demo) and 4 guiding questions (anything not understood, over-engineered, missing, or decided differently).
- **Candidate's findings (verbatim):** "reviewed, no findings, run the fresh AI review"
- **Fresh-context AI review:** a separate reviewer agent was launched with **no access to this conversation, this log or the plan**. It got only the brief, the code, the tests and DESIGN.md, so its review is not anchored on the authoring AI's reasoning. Its findings and the decision on each are recorded below.
- **Reviewer setup:** a general-purpose agent in an isolated git worktree. It was told to read the brief, code, tests and DESIGN.md but **not** this log or the plan, to confirm suspected bugs by running code, and to rank findings by severity.
- **Reviewer's overall verdict (excerpt):** "This meets the brief. Acceptance criteria 1-6 are implemented correctly and tested thoroughly ... Nothing I found corrupts state or breaks capacity or FIFO order. The weak points are message hygiene in the error handlers and a few DESIGN.md claims that are not quite true. Overall the work is much heavier than the 7-8 hour 'proportionate' target." It also re-ran all 12 mutations (all caught) and listed areas found sound: capacity, FIFO, policy, duplicates, drops, atomicity, concurrency, 500 hygiene.
- **Findings and the candidate's decisions.** The AI authored the recommendations; the decisions are the candidate's own selections.

  | # | Finding (reviewer) | Verified by reviewer | Candidate decision |
  |---|---|---|---|
  | 1 | The 503 body echoes raw exception text, which could leak an internal host or another learner's ID | yes | **Accept:** "Fix both" |
  | 2 | 422 echoes raw input, contradicting DESIGN's "raw input is never echoed"; location hard-coded to `body` | yes | **Accept:** "Fix both" |
  | 3 | The records lookup (an external system) runs while holding the offering lock; reads lock unnecessarily; the DESIGN "consistent point in time" claim is overstated | yes | **Accept:** "Fix both" |
  | 4 | Drop is gated on the records system, so an enrolled learner with a missing or unavailable record cannot drop | yes (test double) | **Accept:** "Fix both" |
  | 5 | Rollback after a *partial* promotion is untested: a shared-`_removals` mutation survived all 120 tests | yes | **Accept:** "Fix all" |
  | 6 | About 1,240 lines across 17 modules is heavy for a "proportionate" 7–8 h task | n/a | **Redirected:** "write good readme file overall". The structure is kept, because the candidate explicitly requested architecture, standards and error handling (entries 11 and 13), and the README will explain it (Milestone 7) |
  | 7 | Four DESIGN claims that are not true (logs contain course codes; infrastructure → application.errors; `promoted` holds only one learner; wording of "reaches the front") | yes | **Accept:** "Fix all" |
  | 8 | Nits: `requires-python` 3.14 vs ruff py312; audit list growth; a weak `isinstance(tuple)` test | n/a | **Accept:** "Fix all" (audit growth stays a documented limitation) |

- **Fixes (tests written first: 7 new or changed tests failed, then passed after the fixes):**
  - **#1:** the 503 body is a generic message. The detail is logged at WARNING only.
  - **#2:** domain error messages state the rule (`"course code must be 1-64 characters ..."`) and never echo the value. Course codes are validated in the request model via the domain's normaliser, so a 422 names the exact item (`body.completed_courses.1`).
  - **#3:** `enroll` looks up the requester **before** the transaction. `snapshot()` is lock-free, which is safe because committed rosters are never mutated (copy-on-write plus an atomic reference swap). Records are read inside the lock only for waitlist heads during promotion.
  - **#4:** `drop` asks the roster first. Records are consulted only after the transaction, and only to tell 404 from 409.
  - **#5:** new test `test_rollback_after_a_partial_promotion_discards_the_recorded_removal`.
  - **#7:** DESIGN §2, §4.4, §7, §7a and §11 corrected. Logging changed to `course_count` (data minimisation). The infrastructure docstring was updated.
  - **#8:** `requires-python >= 3.12` **verified** (128 tests and mypy strict pass on 3.12.14, 3.13.15 and 3.14.7). The weak test was replaced with "an old snapshot never changes, and it is frozen".
- **AI self-correction:** after re-capturing the server log, the AI noticed that the corrected DESIGN wording ("never course codes") was itself slightly false: the removal log names the *offering's* missing prerequisite. The wording was made precise rather than the useful log line removed.
- **Housekeeping:** the reviewer's worktree and branch were removed (the probe scripts are kept outside the repo), and `.claude/` was added to `.gitignore`.
- **Verification:**
  - `./scripts/check.sh --mutation` → ruff, format, mypy strict clean; **128 passed**; **16/16 mutations caught**. Four new mutations are regressions for findings #1, #2, #4 and #5; **#5 was the one that previously survived the whole suite.**
  - Live server re-run: `docs/evidence/server-log.txt` now shows `learner_saved learner=L1 course_count=1`.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Candidate review notes:** I reviewed the code with the reading guide, then commissioned a fresh-context AI review. I decided which of its 8 findings to fix, and chose to explain the project's size in the README rather than trim it, because architecture and error handling were goals I had set.

## Entry 16: Milestone 7, README and fresh-environment verification
- **Prompts:** "commit" (approval of entry 15). For reviewer finding #6, the candidate had asked: "write good readme file overall".
- **AI action:**
  - Wrote `README.md`:
    - quick start (uv, and plain pip as an alternative);
    - the **commands used to execute the tests** (a brief deliverable);
    - the rules and ineligible-learner policy at a glance;
    - API quick reference;
    - a map from each brief deliverable to where it is;
    - AC → evidence;
    - project structure;
    - **"Why this much structure?"**, which answers reviewer finding #6;
    - how it was verified;
    - the **limitations and follow-up risks** table (a brief deliverable);
    - an AI-assistance statement.
  - Every number in the README was measured before it was written down.
- **AI self-corrections (found by checking its own README against reality):**
  1. The per-criterion test counts had counted only `test_service.py`. They were replaced with the totals `pytest -k acN` actually selects (7, 7, 4, 10, 41).
  2. The mutation timing was ~17 s, not the "~15 s" first written.
  3. "Tests written first for each milestone" overclaimed. It now names the milestones where it is true (service, API, review fixes).
  4. "The candidate made every decision" was rewritten candidly: the AI wrote most of the code and documents, and proposed options with recommendations; the candidate chose, and the choices are recorded verbatim.
- **Fresh-environment verification:** only the git-tracked files were copied into an empty folder (38 files: no `.venv`, no PDF), then the README was followed literally:
  - `uv sync`, then `./scripts/check.sh --mutation` → ruff and format clean, mypy strict 0 issues, **128 passed**, **16/16 mutations caught**;
  - plain-pip route (`pip install -e . --group dev`, pip 26.3) → **128 passed**;
  - server started from the fresh copy, `/docs` → 200, `./scripts/demo.sh` output **byte-for-byte identical** to `docs/evidence/demo-transcript.txt`;
  - **usability issue found:** port 8000 was already taken on the candidate's machine, so the default command would fail there. A one-line "port in use?" tip was added to the README; the demo's `BASE_URL` override was exercised in this run.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Candidate review notes:** I asked for a README that explains the project as a whole, including why it has this much structure.
