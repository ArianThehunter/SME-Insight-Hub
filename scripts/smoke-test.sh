#!/usr/bin/env bash
# Checks a running stack from the outside. Start one with: docker compose up --build --wait backend frontend
set -euo pipefail

API=${API:-http://localhost:8000}
WEB=${WEB:-http://localhost:5173}

fail() { echo "FAIL: $1" >&2; exit 1; }
pass() { echo "ok: $1"; }

[ "$(curl -fsS "$API/readyz")" = '{"status":"ready"}' ] || fail "API is not ready"
pass "database is reachable and migrated"

email="smoke-$(date +%s)-$RANDOM@example.com"
tokens=$(curl -fsS "$API/api/v1/auth/register" -H 'Content-Type: application/json' -d "{
  \"email\": \"$email\", \"password\": \"Passw0rdX\", \"full_name\": \"Smoke Test\", \"organization_name\": \"Smoke Test\"}")
access=$(jq -er .data.access_token <<<"$tokens")
refresh=$(jq -er .data.refresh_token <<<"$tokens")
[ "$(curl -fsS "$API/api/v1/auth/me" -H "Authorization: Bearer $access" | jq -r .data.email)" = "$email" ] ||
  fail "registered user cannot sign in"
pass "a new organization can register"

printf '%%PDF-1.4\n' | curl -fsS "$API/api/v1/documents/upload" -H "Authorization: Bearer $access" \
  -F 'file=@-;filename=smoke.pdf;type=application/pdf' >/dev/null || fail "upload folder is not writable"
pass "an upload is stored"

curl -fsS "$API/api/v1/auth/revoke" -H 'Content-Type: application/json' -d "{\"refresh_token\": \"$refresh\"}" >/dev/null
status=$(curl -s -o /dev/null -w '%{http_code}' "$API/api/v1/auth/refresh" \
  -H 'Content-Type: application/json' -d "{\"refresh_token\": \"$refresh\"}")
[ "$status" = 401 ] || fail "session still works after signing out (got $status)"
pass "signing out ends the session"

page=$(curl -fsS "$WEB/login")
grep -q "$API/api/v1" <<<"$page" || fail "the page does not know the API address"
curl -fsS -o /dev/null -D - "$API/healthz" -H "Origin: $WEB" | grep -qi "^access-control-allow-origin: $WEB" ||
  fail "the API does not allow requests from the frontend"
pass "the frontend is served and can call the API"
