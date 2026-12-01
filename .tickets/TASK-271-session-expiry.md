Title: API client that sorts every API answer

Status: Completed
Size: S
Tier: major — auth: decides when a change counts as saved or the sign-in as ended
Milestone: M2 — R1
Base: 020368f
Branch: codex/TASK-271
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Session expiry (client)"

Why:
- Pages stay open while a cataloger works, and the Shibboleth session can end
  in the meantime. Every screen must tell "saved", "refused", "sign-in ended"
  and "don't know" apart the same way, or a change is lost silently or sent
  twice. TASK-277 (access gate) and TASK-272 (Admin) build on this.

Scope:
- `frontend/src/api/client.ts`: the one way the app calls the API.
  - `apiGet(path)` and `apiChange(path, body, openedAs)`; `path` is relative
    to `import.meta.env.BASE_URL + 'api/v1/'`.
  - Every call: `fetch(url, {redirect: 'manual', cache: 'no-store',
    credentials: 'same-origin'})`. A change is a POST with
    `Content-Type: application/json`, `JSON.stringify(body)` and
    `X-MarcEdit-Request: <openedAs>`. Never retried.
  - Each call resolves (never rejects) to one of:
    - `saved`: marker `X-MarcEdit-Api: 1`, 2xx, body parses as JSON → data;
    - `session-ended`: `response.type === 'opaqueredirect'`; or 200, 401 or
      403 without the marker; or marked 401 with code `signed-out` (owner,
      2026-12-01: the API seeing nobody signed in means the sign-in ended);
    - `refused`: marked 4xx whose body is a valid error
      (`error.code`, `error.message` strings) → code and message;
    - `unknown`: anything else — 5xx, other unmarked statuses, a marked 4xx
      whose body isn't a valid error, bad or cut-off JSON, network failure.
  - The generated types (`frontend/src/api/generated/`) type `saved` data and
    the error.
- `frontend/src/App.tsx`: its `/me` fetch uses `apiGet('me')`; the shell
  behaves as today (shows the email only when `saved`), since the access gate
  is TASK-277.

Out of scope:
- Acting on the results (covering the page, focus check, screens): TASK-277.
- Messages to the cataloger and reloading after `unknown`: TASK-272.
- Any API change.

Likely files:
- `frontend/src/api/client.ts`, `frontend/src/api/client.test.ts` (new)
- `frontend/src/App.tsx`

Acceptance tests:
- One parametrized test sorts every row: opaque redirect, unmarked 200 HTML,
  unmarked 401, unmarked 403, marked 401 `signed-out` → session-ended;
  marked 400/403/409 with an error body → refused with that code and message;
  marked 403 with a cut-off body, marked 500, unmarked 502, marked 200 with
  cut-off JSON, `fetch` rejecting → unknown; marked 200 JSON → saved with the
  data. Why: a wrong row either loses a change silently or says it failed
  when it saved.
- A change is sent once, as a POST with the JSON content type, the JSON body
  and `X-MarcEdit-Request`, whatever the result (assert on the `fetch`
  arguments for a saved and an unknown result). Why: Flask reads only JSON
  bodies, the server refuses changes without the header, and a retry could
  save twice.
- The existing `App.test.tsx` cases still pass unchanged.

Verification:
- Worker (sandbox): `cd frontend && npm run typecheck && npm test`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests and the frontend in `node:24-slim` (npm ci, typecheck, types:check,
  test, build).

Plan:
- (S)

Handoff:
- Head efd9c9b (build a2a1412 + fix round 1), merged 2026-12-01. Gates on it
  (main unchanged since the base): full suite 2862 passed / 35 skipped; API
  on python:3.9-slim 90 passed; deploy files 45 passed; frontend in
  node:24-slim (npm ci, typecheck, types:check, 18 tests, build). Private
  handoffs: coordination handoffs/TASK-271.md, TASK-271-fr1.md.

Review:
- Plan check (Astra + Neon) found 18 gaps; the ticket was split (TASK-277 is
  the access gate) and the owner decided marked 401 `signed-out` = sign-in
  ended (contract amended).
- Code review (Astra + Neon): two BLOCKING weak tests (marked 500 fixture,
  send-once without a lost response) and three SHOULD FIX items (null `/me`,
  wrong-typed error fields, header email equal to body email), fixed in round 1.
  Rejected: missing In-Progress commit (the prompt asked for one commit);
  `apiGet` as a wrapper. Note: empty error strings are accepted.
