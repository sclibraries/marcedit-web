Title: Ignore a focus check that started before the tab last lost focus

Status: Todo
Size: S
Tier: major — auth: decides whose page is uncovered
Milestone: M2 — R1
Base: (set when Ready)
Branch: codex/TASK-278
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Session expiry (client)"
After: TASK-272 (owner, 2026-12-02: follow-up from the TASK-277 code review, astra-1)

Why:
- On a shared computer, Alice's covered tab regains focus and asks `/me`.
  If that answer is slow and Bob signs in in another tab meanwhile, the old
  answer ("Alice, approved") can uncover Alice's draft in front of Bob. Bob
  can't save anything (the server answers 409 `identity-changed`), but he can
  read her page. The contract says answers that belong to an earlier identity
  are dropped.

Scope:
- `frontend/src/access/AccessGate.tsx`: a focus check whose tab lost focus
  before its answer came back is ignored; the page stays covered, and the
  next focus checks again (still one check at a time).

Out of scope:
- Any other access-state change; server changes.

Likely files:
- `frontend/src/access/AccessGate.tsx`, `frontend/src/access/AccessGate.test.tsx`

Acceptance tests:
- Covered as Alice: focus starts `/me`; the tab loses focus; the answer
  "Alice, approved" arrives; the page stays covered. The next focus calls
  `/me` again and its answer decides (Bob → page ended and Reload offered).
  Why: an answer from before someone else's sign-in never uncovers the page.
- A focus check answered while the tab keeps focus still uncovers the page
  (existing focus test passes unchanged).

Verification:
- Worker (sandbox): `cd frontend && npm run typecheck && npm test`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests and the frontend in `node:24-slim`.

Plan:
- (S)

Handoff:
-

Review:
-
