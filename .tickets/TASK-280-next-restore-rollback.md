Title: Restore and manual rollback for the second service

Status: Todo
Size: M
Tier: major — deploy: replaces the service's data
Milestone: M2 — R1
Base: the local `main` commit that marks this ticket Ready
Branch: codex/TASK-280
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Deploying" (on failure, Rollback, restore failing)
After: TASK-279 (split from TASK-273, 2026-12-03). Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md

Why:
- A bad release must undo itself, and the owner must be able to go back to a
  named backup by hand, with exactly the data it held.

Scope:
- `scripts/next/common.sh`: one restore, used by both: move `data/` aside,
  copy the backup's whole `data/` in its place (never merged: SQLite's `-wal`
  and `-shm` go with it), keep modes, switch `current` to the manifest's
  release, start, wait for health. If any step fails, the service stays
  stopped, the backup and the moved-aside data are kept, and the message
  names both.
- `scripts/next/deploy.sh`: start or health failing after the switch → stop,
  restore the backup just taken, exit non-zero. First deploy (no backup):
  stop, remove `current`, exit non-zero with a message.
- `scripts/next/rollback.sh <backup-name>`: the same checks as deploy (user,
  root, links, lock) and, before stopping anything, refuses a backup that is
  missing, has no manifest, names a release not in `releases/`, or resolves
  outside `backups/`. Then stop and restore.
- Rollback to A doesn't make B deployable again (owner, 2026-12-03): a new
  SHA rolls forward; the script says so when it finishes.

Out of scope:
- Units, sudoers, Apache, watchdog (TASK-274); deploy's checks and backup
  (TASK-279).

Likely files:
- `scripts/next/common.sh`, `scripts/next/deploy.sh`, `scripts/next/rollback.sh`,
  `tests/test_next_deploy.py`

Acceptance tests (in `tests/test_next_deploy.py`, reusing TASK-279's
stand-ins):
- Deploy A → B with B failing health: A runs again on exactly A's data. The
  data is a real SQLite database whose last row exists only in the `-wal`
  (written by a process that exits without closing; the test first shows a
  copy of the main file alone lacks it); B's later writes are gone, and no
  file B created remains. Why: a failed release never keeps or merges its
  data.
- B's start failing: same result.
- First deploy failing health: service stopped, no `current`, exit non-zero.
- A → B → `rollback.sh <backup before B>`: A runs on A's data; the `sudo`
  calls are stop then start of `marcedit-next.service`; deploying B again
  refuses. Why: the manual path works and the same-SHA rule holds.
- Rollback refuses, with no `sudo` call and nothing changed: missing backup,
  no manifest, unknown release, `../` or a symlink out of `backups/`, lock
  held. Why: a bad rollback can't take the service down.
- A restore that fails (a `cp` stand-in failing mid-copy): service stopped,
  backup and moved-aside data both kept and named.
- Restored `0700`/`0600` modes are kept under a permissive umask (`stat`).

Verification:
- Worker (sandbox): `for f in scripts/next/*.sh; do bash -n "$f" || exit 1; done`.
  The tests need Linux (`flock`, bash 5); mark them "not shown".
- Runner (`host_gates`): the full suite in `marcedit-web:r1` (runs these
  tests), the API tests in `python:3.9-slim`, the host deploy-file tests, the
  frontend in `node:24-slim`.

Plan:
1. Restore in `common.sh`; deploy's failure path calls it.
2. `rollback.sh`: checks, then restore.
3. Tests.

Handoff:
-

Review:
-
