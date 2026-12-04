Title: Deploy switch and automatic recovery for the second service

Status: Completed
Size: M
Tier: major — deploy: switches the running release
Milestone: M2 — R1
Base: e29dff3
Branch: codex/TASK-281
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying"
Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md (PyPI on the host; an installed SHA refuses, also after a rollback)
After: TASK-280 (re-planned 2026-12-03).

Why:
- A deploy that fails must leave the old release running on its own data,
  without the owner doing anything.

Scope (`scripts/next/deploy.sh`, after TASK-279's install, using
TASK-280's backup and restore):
- `check_health`: `curl -fsS --max-time 5` to
  `http://127.0.0.1:8503/marcedit-next/api/v1/health` until it answers or
  about 60 s pass.
- Before the first backup, create `backups/` (`0700`) if absent (`backup_data`
  makes only `backups/<time>`, without `-p`; TASK-280).
- With `current` (A): stop (`sudo -n /bin/systemctl stop
  marcedit-next.service`); `backup_data A`; switch `current` to B (new
  link, `mv -T`); start; `check_health`. Exit 0 on success.
- Failures:
  - stop refused: nothing else happens; exit non-zero; B stays installed and
    the message says another deploy needs a new SHA.
  - backup or switch fails: `current` still A, start A, exit non-zero.
  - start or health fails: stop; switch `current` back to A;
    `restore_data` the backup just taken (the name `backup_data`
    prints on stdout; TASK-280, in `scripts/next/backup.sh`); start A; `check_health`; exit
    non-zero. If anything in this recovery fails (including A failing
    health), stop and leave it stopped, naming the backup and the moved-aside
    data.
- First deploy (no `current`): no backup; switch, start, health. On
  failure: stop, remove `current`, move `data` to
  `data.failed-<UTC time>` and make a new empty `0700` `data`; exit
  non-zero.

Out of scope:
- `rollback.sh` (TASK-282); units and sudoers (TASK-274).

Likely files:
- `scripts/next/deploy.sh`, `tests/test_next_deploy.py`

Acceptance tests (The service stand-in: `sudo` accepts only `-n /bin/systemctl stop|start
marcedit-next.service` (anything else fails the test), records each call and,
on start, which release `current` points to; `curl` answers health only for
the release the stand-in last started, as the test scripts it, and checks the
URL `http://127.0.0.1:8503/marcedit-next/api/v1/health` and a `--max-time`.):
- A → B success: calls are stop, start (current → B); backup manifest names
  A; exit 0.
- B healthy only after one 503: success. B never healthy, and B's start
  failing (parametrized): A started again on A's data (B's row and extra
  file existed before recovery and are gone after), exit non-zero. Why: a
  failed release undoes itself.
- Recovery failing (A also unhealthy): the last call is stop; backup and
  moved-aside data named; exit non-zero.
- Stop refused: no backup, no switch, B installed, message about a new SHA.
  Switch failing (a `mv` stand-in): A started, `current` → A.
- First deploy failing health: stopped, no `current`, the failed data in
  `data.failed-*`, an empty `0700` `data`.
- A health request that never answers ends within the bounded wait.

Verification:
- Worker (sandbox): `for f in scripts/next/*.sh; do bash -n "$f" || exit 1; done`.
  The Mac has no `flock` and an old bash, so the tests cannot run there; mark
  them "not shown" with the reason.
- Runner (`host_gates`): the full suite in `marcedit-web:r1` (Linux, bash 5,
  `flock`, Python 3.9; runs `tests/test_next_*.py`), the API tests in
  `python:3.9-slim`, the host deploy-file tests, the frontend in `node:24-slim`.

Plan:
1. `check_health`.
2. Switch path with backup.
3. Recovery paths; first deploy.

Handoff:
- Head 76591fb (build b0733e7 + fix round 1). Gates: full suite 2909 passed / 38 skipped, API 94, deploy 48, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-281.md, -fr1.md.

Review:
- Orchestrator, 2026-12-04: code read (health wait gave up after ~9 s). Code review (Astra) BLOCKING: 15 of 17 fixed in fr1 (recovery restores before switching back, stale link removed, health 12 x 5 s with HTTP 200 only and no curlrc, exact stop and data messages, restore_data prints the moved-aside path, A health-checked after backup/switch failure, tests show A starts on A data); 2 declined (a test root left set on the host; failed first switch has nothing to undo). Neon unavailable (quota); fr1 not re-reviewed. Merged bd73901.
