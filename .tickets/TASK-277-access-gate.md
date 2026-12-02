Title: Access gate and session expiry screens

Status: Completed
Size: M
Tier: major — auth: decides whose page is shown and when work is covered or dropped
Milestone: M2 — R1
Base: 1771f20
Branch: codex/TASK-277
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Session expiry (client)"
After: TASK-271 (split from it after its plan check, 2026-12-01)

Why:
- When a cataloger's sign-in ends mid-edit, typed work must survive, nothing
  may be saved twice, and one person's page must never be shown to another.

Scope:
- `frontend/src/access/accessState.ts`: the access state — `checking`,
  `approved` (email, role), `pending`, `revoked`, `sign-in-needed`,
  `cannot-check`, `covered` (sign-in ended; keeps email and role), `ended`
  (another identity or access lost: page unmounted). Fed by `/me` and by
  client results from TASK-271: `session-ended`, and `refused` with code
  `not-approved` or `identity-changed` (other refused codes, such as
  `admin-only` or `from-settings`, stay with the screen that made the call).
  It exposes email and role to the app.
- `frontend/src/access/AccessGate.tsx`: wraps the shell and every route except
  `/signed-in`.
  - First load calls `/me`: checking; approved → the app; pending and
    revoked → their message only; session-ended → "Sign in to continue" and
    **Sign in again**; unknown → "We couldn't check your access" and Retry.
  - Covered: the page stays mounted with `inert` and `aria-hidden` and is
    visually hidden behind a modal dialog: "Your sign-in ended. This change
    was not saved." and **Sign in again**, which opens
    `import.meta.env.BASE_URL + 'signed-in'` in a new tab. The dialog can't
    be dismissed with Escape.
  - On window focus while covered, call `/me` (one at a time): same email,
    approved → uncovered, with the role from this answer; another email,
    pending or revoked → ended; session-ended or unknown → stays covered and
    checks again on the next focus.
  - Ended: the page is unmounted and Reload offered.
  - Answers to calls made before the page was ended are dropped: they don't
    change the screen.
  - A call's own result goes back to the code that made it, even while
    covered (a late `saved` stays saved and is visible once uncovered).
- `frontend/src/access/SignedIn.tsx`: `/signed-in` route outside the gate and
  shell: "You're signed in. You can close this tab." No API call.
- `frontend/src/App.tsx`: its `/me` call moves into the gate; the sidebar
  email (and later the Admin link) come from the access state.

Out of scope:
- Storing typed work in the browser (the contract forbids it); sign-out;
  the Admin page; "couldn't confirm" handling for changes (TASK-272).

Likely files:
- `frontend/src/access/accessState.ts`, `frontend/src/access/AccessGate.tsx`,
  `frontend/src/access/AccessGate.test.tsx`, `frontend/src/access/SignedIn.tsx`
  (new feature folder)
- `frontend/src/App.tsx`, `frontend/src/App.test.tsx`, `frontend/src/styles.css`

Acceptance tests:
- Changes to existing tests: the `App.test.tsx` cases that expect Home after
  an unmarked 200, a marked 403 or a network failure on `/me` now expect the
  sign-in-needed, pending/revoked or cannot-check screen. This is the intended
  change (the shell no longer opens without a confirmed identity); say so in
  the handoff.
- First load, one parametrized test: approved shows Home and the email;
  pending and revoked show only their message; session-ended shows Sign in
  again; unknown shows Retry, and Retry calls `/me` again.
- After an expiry, text typed in a test-only form is still there when focus
  brings back the same approved person; pressing its button again sends one
  more change and shows it saved. Why: typed work survives; nothing is
  resent by itself.
- While covered, the page content has `inert` and `aria-hidden`, and the
  dialog is modal. The orchestrator checks Tab order and that the page is
  hidden in a real browser.
- Focus while covered: `/me` session-ended or unknown keeps it covered and a
  later focus checks again; another email, pending or revoked unmounts the
  page and offers Reload.
- A marked 403 `not-approved` or 409 `identity-changed` on an ordinary call
  ends the page; a marked 403 `admin-only` doesn't.
- After the page is ended, a late answer to an earlier call shows nothing and
  doesn't replace Reload.
- A late `saved` after another call covered the page is shown as saved once
  uncovered.
- Two calls ending in session-ended at once show one dialog.
- Same email returning with another role: the access state shows the new role.
- `/signed-in` renders without any API call and without the shell.

Verification:
- Worker (sandbox): `cd frontend && npm run typecheck && npm test`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests and the frontend in `node:24-slim`.
- Orchestrator: expiry in a real browser (Playwright answering an API call
  with a redirect to another origin), keyboard and Tab while covered.

Plan:
1. Access state and its transitions.
2. Gate: first load, covered, focus check, ended.
3. `/signed-in`, `App.tsx` wiring, update the existing tests.

Handoff:
- Head 1d44e0b (build 06c2abb + fix round 1), merged 2026-12-02. Gates on it
  (main unchanged since the base): full suite 2862 passed / 35 skipped; API
  on python:3.9-slim 90 passed; deploy files 45 passed; frontend in
  node:24-slim (npm ci, typecheck, types:check, 37 tests, build). The first
  fr1 gate run hit an unrelated benchmark timeout; the rerun passed. Private
  handoffs: coordination handoffs/TASK-277.md, TASK-277-fr1.md.

Review:
- Orchestrator, real browser (Vite + Playwright answering `/me`): redirect to
  another origin, approved, pending, 502 + Retry by keyboard, `/signed-in`
  with no API call. The covered page (Tab order, hidden content) is checked
  on TASK-272, the first screen that makes ordinary calls.
- Code review (Astra + Neon): two BLOCKING weak tests (focus retry, admin-only
  settle), lost routing coverage and a dead focus-refusal branch, plus a
  first-load sign-in dead end, `hidden` on the cover and `role: null`
  fixtures, all fixed in round 1. Rejected: malformed `/me` from our own API;
  null returned to callers of an ended page. Follow-up: TASK-278 (delayed
  focus check across a sign-in by someone else). Note: nested ternary in the
  focus check.
