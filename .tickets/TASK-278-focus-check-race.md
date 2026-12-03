Title: Drop a focus check that an event in the tab made stale

Status: Completed
Size: S
Tier: major — auth: decides whose page is uncovered
Milestone: M2 — R1
Base: 2e2aa5b
Branch: codex/TASK-278
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Session expiry (client)": "Answers that belong to an earlier identity are dropped."
After: TASK-272 (owner, 2026-12-02: follow-up from the TASK-277 code review, astra-1; plan check 2026-12-02 folded in; owner approved 2026-12-03)

Why:
- On a shared computer, Alice's covered tab regains focus and asks `/me`.
  If that answer is slow and Bob signs in in another window meanwhile, the
  old answer ("Alice, approved") can uncover Alice's draft in front of Bob.
  The server still refuses his writes (409 `identity-changed`, or 403
  `admin-only` first on admin routes), but he can read her page.
- What the client can enforce: drop an answer when the tab saw something
  after the check started that makes it stale (lost focus, was hidden, or
  another call reported the sign-in ended). A sign-in elsewhere that this tab
  sees no event for is not caught here; the server's checks above still hold.

Scope:
- `frontend/src/access/AccessGate.tsx`, the focus check on the covered and the
  "Sign in to continue" screens:
  - Replace the one-at-a-time guard (`checkingFocus`) with a check number:
    each focus starts its own `/me` check; window `blur`, the document
    becoming hidden (`visibilitychange` with `document.hidden`), and an
    ordinary call reporting `session-ended` each make every check already
    started stale. A stale answer changes nothing; the latest current one
    decides as today.
  - A focus that arrives while an earlier check is still pending starts a new
    check, so the page can't be left covered with nothing pending.

Out of scope:
- The first-load check (no draft yet, and that screen has no focus check to
  recover with); server changes; how the Admin page treats a returning admin
  whose role was lowered (logged as a separate finding).

Likely files:
- `frontend/src/access/AccessGate.tsx`, `frontend/src/access/AccessGate.test.tsx`

Acceptance tests:
- Covered as Alice, one parametrized test over the three stale-making events
  (window blur, document hidden, an ordinary call ending `session-ended`):
  focus starts `/me`; the event happens; "Alice, approved" arrives; the page
  stays covered. The next focus checks again and its answer decides (Bob →
  page ended, Reload offered). Why: an answer the tab knows is stale never
  uncovers the page.
- Focus, blur, focus again while the first `/me` is pending; the first answer
  arrives (dropped), then the second ("Alice, approved"): uncovered. Why: a
  dropped answer must not leave the page stuck covered.
- "Sign in to continue": focus, blur, then a stale "Alice, approved" answer:
  the screen stays; the next focus's answer decides. Why: a stale answer
  never opens the app under the wrong identity.
- A focus check answered with no stale-making event still uncovers the page
  (the existing focus tests pass).
- Change to an existing test: the expiry test in `AccessGate.test.tsx`
  ("keeps the draft through expiry…") fires focus twice and expects one
  `/me`, which is the guard this ticket removes. It now expects two checks
  (answer both); everything else it asserts stays. Say so in the handoff.

Verification:
- Worker (sandbox): `cd frontend && npm run typecheck && npm test`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests and the frontend in `node:24-slim`.

Plan:
- (S)

Handoff:
- Head e12fb60 (build 5591a65 + fix round 1). Gates: full suite 2866 passed / 35 skipped, API 94, deploy 45, frontend passed. Private handoff: marcedit-web-coordination/handoffs/TASK-278.md, -fr1.md.

Review:
- Orchestrator, 2026-12-03: code read. Code review (Astra) found 3 blocking: two focuses shared a check number, a focus could be missed as the page was covered (pre-existing), and the stuck-check test passed while covered; all fixed in fr1 (listeners for the gate's lifetime, every focus bumps the number, role-based asserts). Second reviewer (Neon) unavailable (quota); fr1 not re-reviewed; owner accepted. Merged 0564e07.
