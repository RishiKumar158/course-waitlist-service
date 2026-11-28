# AI Prompt and Use Record

**Assistant:** Claude Code (Anthropic), model Claude Opus 5.5, used interactively in the terminal in this repository.
**How it was used:** reading the brief, asking clarifying questions, researching libraries, planning, reviewing the plan, drafting code, tests and docs. Every AI-produced change is reviewed by the candidate at a milestone gate before it is committed. Commits carry a `Co-Authored-By: Claude` trailer.
**Data hygiene:** prompts contain no credentials, secrets or personal data. One AI-side privacy action is recorded in entry 8. The only external data the AI touched was public package metadata from PyPI.

Prompts are quoted **verbatim**, including typos. Multiple-choice answers are shown as *question → chosen option*.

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
- **Verification:** candidate compared the summary against the PDF.
- **Candidate review notes:** _to be completed by the candidate_

## Entry 2: Clarify the fallback wording
- **Prompt:** "yes they didn't give starter project, but what about this line did they told anything ? "otherwise use the minimal service or CLI fallback described above""
- **AI response (summary):**
  - Traced "described above" back to the Problem Statement: *"if none is provided, a small service or command-line prototype with an in-memory store is sufficient"*. The same point appears in Candidate Expectations (*"do not build a frontend"*).
  - Noted that the brief leaves language, framework and API shape open, and that the concurrency test becomes optional without a starter.
- **Decision:** Accepted.
- **Informed:** scope: a small service with an in-memory store, no database, no frontend.
- **Verification:** quoted sentences checked against PDF page 1 (Problem Statement) and page 2 (Candidate Expectations).
- **Candidate review notes:** _to be completed by the candidate_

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
- **Candidate review notes:** _to be completed by the candidate (your own reasons for each choice)_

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
- **Candidate review notes:** _to be completed by the candidate_

## Entry 5: Follow-up design questions
- **AI action:** entered plan mode and asked four more multiple-choice questions.
- **Answers:**
  - *Can a dropped or removed learner enroll again?* → Yes, as a fresh request (back of the queue if full)
  - *Can a waitlisted learner use drop to leave?* → Yes (`left_waitlist`, no promotion)
  - *Duplicate enroll response?* → 200 idempotent with `already_*`; repeated drop → 409 `not_enrolled`
  - *Git?* → Local commit per milestone
- **Decision:** Accepted. The candidate selected the options.
- **Informed:** DESIGN §4.2, §4.3, §6, assumptions A3 and A4.
- **Candidate review notes:** _to be completed by the candidate_

## Entry 6: Implementation plan v1
- **AI response (summary):** a 7-milestone plan covering layout, domain model, API table, invariants I1–I6, a concurrency test, a randomised invariant test and mutation checks.
- **Candidate prompt on review (verbatim):** "once more review the plan in detail and check for any gaps or bugs are there and ask me again"
- **Decision:** **Rejected for revision.** The candidate did not approve v1 and asked for a second, detailed review.
- **Candidate review notes:** _to be completed by the candidate_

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
- **Candidate review notes:** _to be completed by the candidate_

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
- **Candidate review notes:** _to be completed by the candidate_

## Entry 9: Milestone 2, design specification
- **AI action:**
  - Drafted `docs/DESIGN.md`: boundary, data model, rules and check order, promotion and policy, invariants, API and status-code rationale, concurrency and persistence, assumptions A1–A8, tradeoffs, AC→test map.
  - Saved the approved plan as `docs/PLAN.md` with a provenance note.
  - Created this log.
- **Candidate prompt:** "commit"
- **Decision:** Accepted.
- **Verification:** the design is checked against the brief's deliverable list (boundary, data/API, invariants, promotion rule, concurrency and persistence, assumptions and tradeoffs). Each rule will be exercised by named tests in Milestones 3–5.
- **Candidate review notes:** _to be completed by the candidate_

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
- **Candidate review notes:** _to be completed by the candidate_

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
- **Candidate review notes:** _to be completed by the candidate_
