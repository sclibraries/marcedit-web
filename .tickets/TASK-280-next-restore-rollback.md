Title: Data backup and restore for the second service

Status: Completed
Size: S
Tier: major — storage: copies and replaces the service's data
Milestone: M2 — R1
Base: a847c6b
Branch: codex/TASK-280
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying"
Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md (PyPI on the host; an installed SHA refuses, also after a rollback)
After: TASK-279 (re-planned 2026-12-03).

Why:
- A deploy keeps a whole copy of the data it can go back to, and going back
  puts exactly that copy in place, never a mix.

Scope (`scripts/next/common.sh`, no service control here):
- `backup_data <release>`: `mkdir` (not `-p`) a new `backups/<UTC
  time>`, refusing if the name exists; `cp -a data` into it; write
  `manifest` (one line: the release SHA) last. On failure remove only the
  folder this call created; an existing backup is never touched.
- `check_backup <name>`: `<name>` is a plain folder directly under
  `backups/` (no `/`, no `..`, not a symlink), with a real `data/`
  folder and a regular `manifest` naming one SHA that is a real folder
  directly under `releases/`.
- `restore_data <name>`: `check_backup`; move `data` to a new
  `data.before-<UTC time>` (refusing an existing name); `cp -a` the
  backup's `data` to `data`. On failure it reports where the old data
  and the backup are (both kept); if the move itself failed, the old data is
  still at `data` and it says so.

Out of scope:
- Stopping and starting, switching `current` (TASK-281, TASK-282).

Likely files:
- `scripts/next/common.sh`, `tests/test_next_deploy.py`

Acceptance tests (functions called through `bash -c 'source …'` in a
temporary root):
- Backup then restore brings back exactly the old data: a real SQLite
  database whose last row is only in the `-wal` (written by a process that
  exits without closing; the test first shows that the main file copied alone
  lacks the row), and the `-wal` and `-shm` files are byte-for-byte the
  backed-up ones before SQLite opens them; rows and files added after the
  backup are gone. Why: never a merge of two states.
- Modes: `0700` folders and `0600` files keep them in the backup and after
  restore, under umask 000 (`stat`).
- A `cp` stand-in that writes part and fails: the partial backup is
  removed and has no manifest; a backup whose name already exists is left
  byte-for-byte unchanged and the call refuses.
- `check_backup` refuses (parametrized): missing, `../x`, a symlink out,
  no manifest, manifest a symlink, two lines, unknown release, `data` a
  symlink or missing.
- Restore failing mid-copy keeps `data.before-*` and the backup and names
  both.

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
- Head 51d8a4b (build 83f689f + fix round 1). Gates: full suite 2900 passed / 38 skipped, API 94 (one flaky Waitress teardown failure, passed on rerun), deploy 48, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-280.md, -fr1.md.

Review:
- Orchestrator, 2026-12-04: code read. Code review (Astra) BLOCKING: 10 of 13 fixed in fr1 (restore stages in `data.restoring-*` before swapping, `data` must be a directory, backup prints its name, messages name only existing paths, backup code moved to `scripts/next/backup.sh`, shared helpers, three tests tightened); 3 declined (need hand-made manifests, links in `data`, or inode exhaustion). Neon unavailable (quota); fr1 not re-reviewed. Merged 03bbba3.
