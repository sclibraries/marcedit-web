Title: Host checks and release install for the second service

Status: Completed
Size: S
Tier: major — deploy: guards that keep the scripts away from production
Milestone: M2 — R1
Base: d0d1c75
Branch: codex/TASK-279
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying"
Decisions: marcedit-web-coordination/docs/decisions/2026-12-03-task-273-package-source-and-same-sha.md (PyPI on the host; an installed SHA refuses, also after a rollback)
After: TASK-273. Re-planned 2026-12-03 after two plan checks into TASK-279 (checks, install), TASK-280 (backup and restore), TASK-281 (deploy), TASK-282 (rollback).

Why:
- Every host script must refuse to run anywhere near production, and a new
  release must be complete and checked before anything stops.

Scope:
- `scripts/next/common.sh` (sourced by deploy and rollback):
  - `check_host`: effective user (`id -un`) must be `marcedit-next`; the
    root (`/opt/marcedit-next`, or `MARCEDIT_NEXT_ROOT`) must not be, be
    inside or contain `/var/www/html` (always checked) or
    `MARCEDIT_NEXT_EXTRA_PROTECTED` (tests add a stand-in; it can only add
    to the check), symlinks resolved on both sides; `data`, `backups`,
    `releases`, `.deploy.lock` and any `releases/.tmp-*` must not be
    symlinks; `current`, if present, must point to a directory directly
    under `releases/` (a dangling or outside link refuses).
  - `take_lock`: `flock -n` on `<root>/.deploy.lock` (created if absent,
    after the checks); a second holder refuses at once.
  - `install_release <archive>`: the archive is `marcedit-next-<sha>.tar.gz`
    (TASK-273's name, wrapper folder `marcedit-next-<sha>/`); its
    `.sha256` must name that file and match it; `releases/<sha>` existing
    refuses (owner: a new SHA rolls forward). Unpack the wrapper's contents to
    `releases/.tmp-<sha>`, `python3.9 -m venv .venv`, `.venv/bin/python -m
    pip install -r requirements-api.txt`, rename to `releases/<sha>`. Any
    failure removes the temporary folder and leaves everything else as it was.
- `scripts/next/deploy.sh <archive>` for now: `check_host`, `take_lock`,
  `install_release`, then says the release is installed (TASK-281 adds the
  switch).

Out of scope:
- Stopping, backup, switching (TASK-280, TASK-281); rollback (TASK-282);
  units and sudoers (TASK-274).

Likely files:
- `scripts/next/common.sh`, `scripts/next/deploy.sh`, `tests/test_next_deploy.py`
  (Linux-only; TASK-274's host tests use their own module)

Acceptance tests (Tests run the real scripts in a temporary root as an ordinary user, with
stand-ins on PATH where the host differs: `id` (reports the user),
`sudo` (records every call; none expected here); a synthetic archive in
TASK-273's layout with an empty `requirements-api.txt` and
`PIP_NO_INDEX=1`, so the real venv and pip run offline):
- One parametrized refusal test, each leaving the tree byte-for-byte as it
  was and no `sudo` call: user root, `marcedit`, another user; root equal
  to, inside, containing, or a symlink to the protected stand-in (a
  similarly named sibling is allowed); `MARCEDIT_NEXT_ROOT=/var/www/html/next`
  refuses with `MARCEDIT_NEXT_EXTRA_PROTECTED` set (paths resolved with
  `realpath -m`, so the folder needn't exist); `data` or `.deploy.lock` a symlink; `current` dangling or
  outside `releases/`; checksum file for another file, or wrong digest;
  SHA already installed; lock held by another process. Why: nothing reaches
  production or races.
- Install: `releases/<sha>/requirements-api.txt` and `frontend/dist/` are
  directly inside (no extra folder level); after `.tmp-<sha>` is gone,
  `releases/<sha>/.venv/bin/python -I -c` reports `sys.prefix` as that
  `.venv` and imports its `pip` from there. Why: the venv works after the
  rename.
- A requirement pip can't install offline leaves no `.tmp-*` and no
  `releases/<sha>`.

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
- Head 8018fb8 (build 59394ac + review fix round 1). Gates: full suite 2887 passed / 38 skipped (deploy tests in r1), API 94, deploy files 48, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-279.md, -fr1.md.

Review:
- Orchestrator, 2026-12-03: code read. Code review (Astra) BLOCKING: 10 of 21 fixed in fr1 (stale staging cleared under the lock, app files required, `current` must be `releases/<sha>`, lowercase SHA only, sidecar beside the argument compared byte for byte, test decoy and deadline, skip only off Linux, one overlap loop and one cleanup); 11 declined as needing an attacker on the host or NOTE (runs/TASK-279/findings.md). Neon unavailable (quota); fr1 not re-reviewed; owner accepted. Merged 7c64698.
