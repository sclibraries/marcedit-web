Title: Manual rollback for the second service

Status: Completed
Size: S
Tier: major — deploy: replaces the running release and its data by hand
Milestone: M2 — R1
Base: 2aeb436
Branch: codex/TASK-282
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying"
Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md (PyPI on the host; an installed SHA refuses, also after a rollback)
After: TASK-281 (re-planned 2026-12-03).

Why:
- The owner can go back to a named backup by hand, with the release and data
  it holds.

Scope:
- `scripts/next/rollback.sh <backup-name>`, run like deploy (from the
  folder the scripts were copied to): `check_host`, `take_lock`,
  `check_backup` before stopping anything; then stop, `restore_data`, switch
  `current` to the manifest's release, start, `check_health` (restore before
  the switch, so a failed restore leaves `current` matching `data`; TASK-281).
- Move deploy's `stop_service`, `start_service`, `switch_current` and
  `check_health` unchanged from `deploy.sh` into `scripts/next/service.sh`,
  sourced by `common.sh` like `backup.sh`; deploy and rollback both use them. Any
  failure after the stop leaves the service stopped and names the backup and
  the moved-aside data. When done it says that the newer release can't be
  deployed again and a new SHA rolls forward (owner, 2026-12-03).

Out of scope:
- Anything deploy does; units and sudoers (TASK-274).

Likely files:
- `scripts/next/rollback.sh`, `scripts/next/service.sh` (new),
  `scripts/next/deploy.sh`, `scripts/next/common.sh`, `tests/test_next_deploy.py`

Acceptance tests (The service stand-in: `sudo` accepts only `-n /bin/systemctl stop|start
marcedit-next.service` (anything else fails the test), records each call and,
on start, which release `current` points to; `curl` answers health only for
the release the stand-in last started, as the test scripts it, and checks the
URL `http://127.0.0.1:8503/marcedit-next/api/v1/health` and a `--max-time`.):
- A → B → `rollback.sh <backup before B>`: calls are stop, start
  (current → A); A's data is back; deploying B again refuses. Why: the
  manual path works and the same-SHA rule holds.
- Refusals with no `sudo` call and the tree unchanged: one bad backup case
  (`check_backup` is tested in TASK-280), wrong user, and a deploy
  holding the lock (paused inside the `sudo` stand-in) while rollback
  starts. Why: one lock covers both commands.
- Health failing after the restore: the last call is stop; backup and
  moved-aside data named; exit non-zero.

Verification:
- Worker (sandbox): `for f in scripts/next/*.sh; do bash -n "$f" || exit 1; done`.
  The Mac has no `flock` and an old bash, so the tests cannot run there; mark
  them "not shown" with the reason.
- Runner (`host_gates`): the full suite in `marcedit-web:r1` (Linux, bash 5,
  `flock`, Python 3.9; runs `tests/test_next_*.py`), the API tests in
  `python:3.9-slim`, the host deploy-file tests, the frontend in `node:24-slim`.

Plan:
- (S)

Handoff:
- Head be30394 (build 068eda6 + fix round 1). Gates: full suite 2914 passed / 38 skipped, API 94, deploy 48, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-282.md, -fr1.md.

Review:
- Orchestrator, 2026-12-04: code read. Code review (Astra) BLOCKING: 6 of 9 fixed in fr1 (rollback.sh executable, one location helper that names `current` and whether `data` exists, success test picks the older of two backups, lock test pauses a real deploy); 3 declined (owner interrupting their own run, hand-made manifest, lock file created before refusal). Service functions moved unchanged to `scripts/next/service.sh`. Neon unavailable (quota); fr1 not re-reviewed. Merged fc3b244.
