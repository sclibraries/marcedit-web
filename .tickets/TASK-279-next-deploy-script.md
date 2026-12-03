Title: Deploy script for the second service

Status: Todo
Size: M
Tier: major — deploy: switches the running release and copies its data
Milestone: M2 — R1
Base: the local `main` commit that marks this ticket Ready
Branch: codex/TASK-279
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying" (Deploy)
After: TASK-273 (split from it, 2026-12-03). Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md

Why:
- Catalogers test the new app on libtools2 beside production, which must not
  be touched; every deploy keeps a copy of the data it can go back to.

Scope:
- `scripts/next/deploy.sh <archive>` and `scripts/next/common.sh` (sourced;
  what TASK-280's rollback reuses). Run on the host as `marcedit-next`, from
  the folder the archive and the scripts were copied to (outside `releases/`),
  so the first deploy needs no `current`.
- Root `/opt/marcedit-next`, or `MARCEDIT_NEXT_ROOT` (tests).
- Before changing anything, refuse: effective user (`id -un`) other than
  `marcedit-next`; a root that is, is inside, or contains `/var/www/html`
  (symlinks followed, both sides resolved); `data`, `backups`, `releases` or
  `current` under the root being a symlink to elsewhere (`current` may only
  point into `releases/`); a missing or wrong `<archive>.sha256`; an SHA already
  in `releases/`; another deploy or rollback holding the lock
  (`flock -n` on `<root>/.deploy.lock`).
- Unpack to `releases/.tmp-<sha>`, make its venv with the host's `python3.9 -m
  venv` and `.venv/bin/python -m pip install -r requirements-api.txt` (PyPI,
  owner 2026-12-03), rename to `releases/<sha>`. A failure here removes the
  temporary folder and changes nothing else. The service and runbooks call
  the venv only as `.venv/bin/python -m …` (scripts made by pip keep the
  temporary path).
- Then: stop (`sudo -n /bin/systemctl stop marcedit-next.service`; the exact
  command TASK-274's sudoers rule allows); copy `data/` to
  `backups/<UTC time>/data` keeping modes; write `backups/<time>/manifest`
  (the release it belongs to) last; switch `current` (atomic `ln -sfn` to a
  temporary link, `mv -T`); start; wait for
  `curl -fsS http://127.0.0.1:8503/marcedit-next/api/v1/health` (bounded,
  about 60 s). Success exits 0.
- Failures after the stop: stop refused → nothing copied or switched, exit
  non-zero; backup fails → partial backup removed (never a manifest), old
  release started, exit non-zero. Start or health failing after the switch →
  stop and exit non-zero with the backup's path; switching back and putting
  `data/` back is TASK-280 (both merge before any host use, TASK-275). First
  deploy (no `current`): no backup is taken.

Out of scope:
- Putting data back and `rollback.sh` (TASK-280); units, sudoers, Apache
  (TASK-274); `scripts/deploy.sh`.

Likely files:
- `scripts/next/deploy.sh`, `scripts/next/common.sh`, `tests/test_next_deploy.py`

Acceptance tests (`tests/test_next_deploy.py`, the real scripts in a temporary
root with stand-ins on PATH: `id`, `sudo` (records its arguments, fails on any
other command or unit), `curl` (checks the URL; scripted answers), `sleep`;
a small synthetic archive whose `requirements-api.txt` needs nothing, with
`PIP_NO_INDEX=1`, so the real venv and pip run offline):
- A → B success: backup of A's data with a manifest naming A, written after
  the copy; `current` → B; the `sudo` calls are exactly stop then start of
  `marcedit-next.service`; health answered after one 503. Why: the normal
  path keeps a usable copy and touches only this service.
- The renamed release's `.venv/bin/python -c 'import sys'` runs after
  `.tmp-<sha>` is gone. Why: the venv survives the rename.
- Refusals with no change at all (no `sudo` call, tree unchanged), one
  parametrized test: user root, `marcedit`, another user; root equal to,
  inside, containing, or a symlink to a temporary stand-in for
  `/var/www/html` (the check takes it from `MARCEDIT_NEXT_WEB_ROOT` in tests
  only), while a similarly named sibling is allowed; `data` linked outside;
  wrong checksum; SHA already installed; lock held by another process paused
  inside a stand-in. Why: nothing reaches production or races.
- A pip install that fails (requirement not available offline) leaves the
  running release, `current` and the service untouched.
- Stop refused: no copy, no switch. Backup failure (a `cp` stand-in that
  writes part and fails): old release started, no backup left with a
  manifest. Health failing for the whole wait: the service is stopped, exit
  non-zero, the backup and its manifest kept.
- First deploy: no backup is taken.
- Backup modes: `0700` folders and `0600` files keep their modes under a
  permissive umask (`stat`).

Verification:
- Worker (sandbox): `for f in scripts/next/*.sh; do bash -n "$f" || exit 1; done`.
  The Mac has no `flock` and an old bash, so the tests can't run there; mark
  them "not shown" and leave them to the runner.
- Runner (`host_gates`): the full suite in `marcedit-web:r1` (Linux bash 5,
  `flock`, Python 3.9: runs these tests), the API tests in `python:3.9-slim`,
  the host deploy-file tests, the frontend in `node:24-slim`.

Plan:
1. `common.sh`: identity, root and link checks, lock.
2. `deploy.sh`: checksum, unpack, venv, rename.
3. Stop, backup with manifest, switch, start, health; failure paths.
4. Tests, one stand-in folder shared by all.

Handoff:
-

Review:
-
