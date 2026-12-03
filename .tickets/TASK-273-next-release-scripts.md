Title: Release build script for the second service

Status: Completed
Size: S
Tier: major — deploy: makes the archive the host installs
Milestone: M2 — R1
Base: 74d5c9c
Branch: codex/TASK-273
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Deploying" (Build)
After: TASK-270. Split 2026-12-03 after its plan check into this (build), TASK-279 (deploy) and TASK-280 (restore and rollback).

Why:
- The host gets one checked archive with exactly what the app needs, built from
  committed code, so what catalogers test is what was reviewed.

Scope:
- `scripts/next/build-release.sh`, run on the owner's Mac from the repo root:
  refuses a dirty tree (tracked or untracked files outside `.gitignore`);
  builds the frontend in `node:24-slim` from `git archive HEAD`; writes
  `dist-release/marcedit-next-<sha>.tar.gz` and
  `dist-release/marcedit-next-<sha>.tar.gz.sha256` (`sha256sum` format).
- The archive's top folder is `marcedit-next-<sha>/` and holds, from
  `git archive HEAD`: `marcedit_web/` (package, `api/`, `lib/`, `schemas/`),
  `requirements-api.txt`, `scripts/next/`; plus `frontend/dist/` from the
  build. Nothing else.
- `dist-release/` in `.gitignore`.

Out of scope:
- Deploy, restore and rollback (TASK-279, TASK-280); units and Apache
  (TASK-274); `scripts/deploy.sh`.

Likely files:
- `scripts/next/build-release.sh` (new folder `scripts/next/`: release scripts
  for the second service), `tests/test_next_build.py`, `.gitignore`

Acceptance tests (`tests/test_next_build.py`, runs the real script with real
Git and Docker in a temporary `git clone` of the committed HEAD; skipped with
a reason when `docker` isn't on PATH, so the containers in the full suite skip
it and the host gate runs it):
- A clean clone builds; the `.sha256` file matches the archive; the archive
  holds `marcedit_web/api/__init__.py`, `marcedit_web/schemas/api/`,
  `requirements-api.txt`, `scripts/next/build-release.sh` and
  `frontend/dist/index.html` with the assets it references, and no `.env*`,
  `.streamlit/`, `*.pem`, `*.key`, `data/`, `.tickets/`, `tests/`,
  `node_modules/` or `frontend/src/`. Why: the host gets what runs and
  nothing private.
- A changed tracked file, and an untracked file, each refuse before any
  container runs, with a message naming the problem. Why: the archive is
  always a reviewed commit.

Verification:
- Worker (sandbox): `bash -n scripts/next/build-release.sh` (Docker isn't
  available to you; mark the build tests "not shown").
- Runner (`host_gates`): the full suite in `marcedit-web:r1`, the API tests in
  `python:3.9-slim`, the host deploy-file tests with
  `tests/test_next_build.py` added (Mac, real Docker), the frontend in
  `node:24-slim`.

Plan:
- (S)

Handoff:
- Head ffcb8c4 (build 1e68fe7, runner fix 80c7b1d for BSD tar AppleDouble files, review fix round 1). Gates: full suite 2866 passed / 38 skipped, API 94, deploy files 48 (incl. the real Docker build), frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-273.md, -fr1.md.

Review:
- Orchestrator, 2026-12-03: code read. Code review (Astra) BLOCKING: 9 of 14 fixed in fr1 (exports pinned to one SHA, archive limited to package/api/lib/schemas, archive and checksum staged then moved, untracked files always counted, no tar xattrs, test skips, anchored ignore); 5 declined (committed-only input, owner's own Git config, NOTE level). Neon unavailable (quota); fr1 not re-reviewed; owner accepted. Merged 546fb44.
