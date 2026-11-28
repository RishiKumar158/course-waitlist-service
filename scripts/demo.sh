#!/usr/bin/env bash
# End-to-end demo against a running server (default offering: CS201, capacity 3, prerequisite CS101).
#   Terminal 1:  uv run uvicorn waitlist.main:app
#   Terminal 2:  ./scripts/demo.sh            (or BASE_URL=http://host:port ./scripts/demo.sh)
set -euo pipefail
BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"

call() {  # call METHOD PATH [JSON_BODY]
  local method="$1" path="$2" body="${3:-}"
  echo "\$ $method $path ${body}"
  if [[ -n "$body" ]]; then
    curl -sS -X "$method" "$BASE_URL$path" -H 'content-type: application/json' -d "$body" -w '\n  -> HTTP %{http_code}\n'
  else
    curl -sS -X "$method" "$BASE_URL$path" -w '\n  -> HTTP %{http_code}\n'
  fi
}

echo "== 1. Register five learners who have completed CS101"
for id in L1 L2 L3 L4 L5; do call PUT "/learners/$id" '{"completed_courses":["CS101"]}'; done

echo; echo "== 2. L1-L3 take the three seats; L4 and L5 join the waitlist"
for id in L1 L2 L3 L4 L5; do call POST /offering/enrollments "{\"learner_id\":\"$id\"}"; done

echo; echo "== 3. Duplicate request is idempotent (200, changed=false)"
call POST /offering/enrollments '{"learner_id":"L4"}'

echo; echo "== 4. L4's CS101 completion is revoked while waiting (stays queued until the front)"
call PUT /learners/L4 '{"completed_courses":[]}'

echo; echo "== 4b. L4 asks again: still queued, but warned about the missing prerequisite"
call POST /offering/enrollments '{"learner_id":"L4"}'

echo; echo "== 5. L1 drops: L4 is at the head but ineligible -> removed; L5 promoted"
call DELETE /offering/enrollments/L1

echo; echo "== 6. Repeated drop is rejected without changing state (409)"
call DELETE /offering/enrollments/L1

echo; echo "== 7. Malformed request (422, same body shape)"
call POST /offering/enrollments '{"learner_id":"bad id"}'

echo; echo "== 8. Final state"
call GET /offering
