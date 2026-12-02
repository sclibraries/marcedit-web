Title: Admin page

Status: Completed
Size: M
Tier: normal — new screen on reviewed routes; API messages only change wording and code
Milestone: M2 — R1
Base: cfba911
Branch: codex/TASK-272
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only)
After: TASK-277

Why:
- Parity row 2: admins approve or deny people, set roles and manage domains.

Scope:
- `marcedit_web/api/admin.py`: an invalid body answers 400 `invalid-request`
  "Check the email, domain or role and try again."; an unknown email answers
  404 `not-found` "No one with that email has signed in yet." (today both are
  the generic "The request could not be completed."; TASK-269 review).
- `/admin` in the shell (`frontend/src/App.tsx`), with an Admin link in the
  sidebar shown only when the access state's role is `admin`.
- `frontend/src/admin/`: the page over TASK-269's routes, made through
  TASK-277's `useAccess().call` with `apiGet`/`apiChange` (`openedAs` = the
  access state's email). Waiting people (`pending`) first, then everyone
  else, then domains.
  - Pending: Approve, Deny (revoke). Approved: Revoke, and a role change.
    Revoked: Approve. Domains: Remove, and an Add field.
  - Entries with `from_settings` say "From settings" and have no revoke,
    demote or remove button.
  - Removing your own admin role or revoking yourself asks first in the page
    (no `window.confirm`); after it is saved the app reloads at its base
    (`window.location.assign(import.meta.env.BASE_URL)`) so access is checked
    again.
  - A cataloger who opens `/admin` sees the API's `admin-only` message and no
    lists.

Out of scope:
- Search, paging, bulk changes; any API route or schema change.

Likely files:
- `marcedit_web/api/admin.py`, `tests/api/test_admin.py`
- `frontend/src/admin/AdminPage.tsx`, `frontend/src/admin/adminAccess.ts`
  (types, list order, which buttons a row has), `frontend/src/admin/AdminPage.test.tsx`
  (new feature folder: the Admin page)
- `frontend/src/App.tsx`, `frontend/src/styles.css`

Acceptance tests:
- API: an unknown email on revoke and on role is 404 `not-found`, and an extra
  field on role and on domain is 400 `invalid-request`, each with its plain
  message and nothing written (the four rows the TASK-269 review found
  untested; extend `test_admin_rejects_invalid_bodies_without_writing`).
- Approve, deny, change role, add and remove a domain each show the list from
  that change's answer, so the page never shows a change that wasn't saved.
- One change at a time: while one is being sent every change button is
  disabled, so an older list can't replace a newer one.
- A refused change shows its message beside that row (or the Add field) and
  leaves the rest usable; typed domain text stays.
- `from_settings` people and domains have no revoke, demote or remove button.
- Removing your own admin role asks first; Cancel sends nothing; confirming
  sends it and then reloads at the base.
- An `unknown` result shows "We couldn't confirm whether this was saved."
  beside that change (never "not saved": the first request may still finish),
  then loads the list again from `/admin/access`; no change can be sent until
  a load succeeds, and a failed load offers Load again (contract "Session
  expiry", host acceptance 6).
- The Admin link shows for admins only; a cataloger at `/admin` sees the
  `admin-only` message.
- The orchestrator uses it by keyboard in a real browser, and checks
  TASK-277's covered page there (Tab stays in the dialog; the page is hidden).

Verification:
- Worker (sandbox): `.venv/bin/python -m pytest -q tests/api/test_admin.py`;
  `cd frontend && npm run typecheck && npm test`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests and the frontend in `node:24-slim`.

Plan:
1. API messages and the four test rows.
2. `adminAccess.ts`: types from `api/generated/admin-access`, list order, the
   buttons each row has.
3. `AdminPage.tsx`: load, one change at a time, per-row messages, unknown →
   reload, the self-change prompt.
4. Route and admin-only sidebar link in `App.tsx`; tests.

Handoff:
- Head ca2983e (build 3b1082d + fix round 1). Gates: full suite 2866 passed / 35 skipped, API 94, deploy 45, frontend 49. Private handoff: marcedit-web-coordination/handoffs/TASK-272.md, -fr1.md.

Review:
- Orchestrator, 2026-12-02: code read; real-browser keyboard check passed after fix round 1 (focus returns to the row after a change or Cancel); TASK-277 covered page checked (focus and Tab stay on Sign in again, page hidden, typed text kept, resend saves once). Removed row → heading focus shown by unit test only. Cleanup noted: AdminPage.tsx 309 lines, repeated focus-target calls. Merged c1639b5.
