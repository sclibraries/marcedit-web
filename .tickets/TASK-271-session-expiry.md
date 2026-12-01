Title: API client and session expiry

Status: Todo
Size: M
Tier: major — auth: decides when a change counts as saved and whose session a page belongs to
Milestone: M2 — R1
Base: the local `main` commit that adds this ticket
Branch: codex/TASK-271
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Session expiry (client)"

Why:
- Catalogers keep pages open for hours. An expired Shibboleth session must
  never lose typed work, send a change twice, or save one person's work under
  another's name.

Scope:
- `frontend/src/api/client.ts`: the one way the app calls the API. Every call
  uses `fetch(url, {redirect: 'manual', cache: 'no-store', credentials:
  'same-origin'})`; a change (any method but GET) also sends
  `X-MarcEdit-Request: <email the page opened as>` and a JSON body. It never
  retries. Each call resolves to one of:
  - `saved` (marker `X-MarcEdit-Api: 1`, 2xx, JSON parsed) with the data;
  - `refused` (marker, 4xx) with the error's `code` and `message`;
  - `session-ended`: `opaqueredirect`; or 200, 401 or 403 without the marker;
    or a marked 401 (`signed-out`: the API saw nobody signed in);
  - `unknown`: anything else (5xx, unmarked other statuses, bad or cut-off
    JSON, network failure).
  `session-ended`, a marked 403 `not-approved` and a marked 409
  `identity-changed` are also reported to the access state below.
- `frontend/src/access/`: the access state and its screens, wrapping every
  route in `App.tsx`:
  - first load calls `/me`: checking access; approved shows the app; `pending`
    and `revoked` show their message and nothing else;
  - session ended: the page stays mounted but covered by a dialog — "Your
    sign-in ended. This change was not saved." and **Sign in again**, which
    opens `signed-in` under the app base path (`import.meta.env.BASE_URL + 'signed-in'`) in a new tab. The covered page is `inert` and
    hidden from view, so it can't be read or operated;
  - when the window regains focus while covered, call `/me` once: same email
    and approved → uncover, everything typed still there; anyone else, not
    approved, or a marked 403/409 as above → unmount the page and offer
    Reload;
  - after the identity changed, answers to calls made by the earlier page are
    dropped (they neither show data nor change the screen).
- A "couldn't confirm" message for `unknown`: "We couldn't confirm whether
  this was saved." It never says "not saved", because the first request may
  still finish. Exported for screens to show where the change was made; it
  doesn't cover the page.
- A `/signed-in` route: "You're signed in. You can close this tab." No `/me`
  call needed.
- `App.tsx`: its own `/me` fetch goes; the signed-in email comes from the
  access state.

Out of scope:
- Storing typed work in the browser (the contract forbids it); sign-out; the
  Admin page and its "load the current state before allowing the change again"
  after `unknown` (TASK-272, which has a list to reload); any API change.
- A dev proxy for expiry: the orchestrator checks the opaque redirect in a
  real browser with Playwright request interception instead.

Likely files:
- `frontend/src/api/client.ts`, `frontend/src/api/client.test.ts` (new; the
  folder already holds the generated API types)
- `frontend/src/access/` (new feature folder: access state and screens, with
  tests beside), e.g. `accessState.ts`, `AccessGate.tsx`, `SignedIn.tsx`,
  `CouldNotConfirm.tsx`
- `frontend/src/App.tsx`, `frontend/src/App.test.tsx`, `frontend/src/styles.css`

Acceptance tests:
- The client sorts every row of the contract's table (one parametrized test):
  opaque redirect, 200 HTML without the marker, 403 without the marker and
  marked 401 → session ended; marked 403/409/400 → refused with its message;
  marked 500, 502 without the marker, cut-off JSON, network failure →
  unknown; marked 200 JSON → saved. Why: a wrong row either loses a change
  silently or tells the cataloger it failed when it saved.
- A change sends `X-MarcEdit-Request` with the page's email and is sent
  exactly once whatever the result. Why: the server refuses changes without
  it, and a retry could save twice.
- After an expiry, text typed in a form (a test-only form using the client)
  is still there when the same person is approved on focus, and exactly one
  change was sent in all. Why: typed work survives.
- While covered, the page content is `inert` and the dialog is the only thing
  a screen reader or the keyboard reaches. Why: old data isn't readable after
  sign-in ends.
- A change that answers `saved` after another call reported the expiry is
  shown as saved. Why: it was saved.
- Two calls that end in session-ended at once show one dialog.
- If `/me` on focus returns another email, `pending` or `revoked`, the old
  page is unmounted and Reload offered; an answer arriving afterwards for the
  old page shows nothing. Why: one person's work never appears under another.
- An `unknown` result shows "We couldn't confirm whether this was saved." and
  no "not saved".
- Pending and revoked identities see only their message (extend the existing
  `App.test.tsx` cases rather than duplicating them).

Verification:
- Worker (sandbox): `cd frontend && npm run typecheck && npm test` (the
  worktree has `node_modules` installed before the round).
- Runner (`host_gates`): the full suite, the API tests and the frontend in
  `node:24-slim` (npm ci, typecheck, types:check, test, build).

Plan:
1. Client and its result table, with the parametrized test.
2. Access state: identity, covered/unmounted, dropping old answers, focus
   check.
3. Screens and the `/signed-in` route; wire into `App.tsx`.

Handoff:
-

Review:
-
