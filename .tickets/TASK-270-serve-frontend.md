Title: Serve the frontend build from Flask

Status: Completed
Size: S
Tier: normal — changes what the API answers for non-API paths; no new dependencies
Milestone: M2 — R1
Base: the local `main` commit that adds this ticket
Branch: codex/TASK-270
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only; quoted in the prompt)
Split from the first TASK-270 after its plan check (runs/TASK-270/01-verify.*); the
React toolchain and shell are TASK-276.

Why:
- The built frontend must open from one URL under `/marcedit-next/`, including
  a reload on a deep link, without a mistyped API call ever looking like
  success to the browser.

Scope:
- `marcedit_web/api/static.py`, wired into `create_app`:
  - Folder: `MARCEDIT_WEB_FRONTEND_DIST`, read in `create_app`, default
    `frontend/dist` at the repository root (a release keeps it at
    `releases/<sha>/frontend/dist`). If the folder or its `index.html` is
    missing, the app still starts and serves no frontend file at all: non-API
    GETs get the existing JSON 404.
  - Serve from a `NotFound` error handler, not catch-all routes, so existing
    API routes keep their 405 for a wrong method. In the handler, for GET/HEAD
    on a path that is not `/api` or under `/api/` (segment match: `/apiary` is
    a frontend path): a file that exists in the folder is served with
    `flask.send_from_directory`; a missing file under `/assets/` is the JSON
    404; anything else returns `index.html`. Every other case is the JSON 404
    as today. No path logic of its own beyond that.
  - `Flask(__name__, static_folder=None)`: the default `/static/` route goes.
  - Headers: CSP and `nosniff` on every response, as today. Every response
    keeps `X-MarcEdit-Api: 1` and `Cache-Control: no-store` **except a file
    actually served from the folder**: those have no marker; files under
    `assets/` are `public, max-age=31536000, immutable`; every other file,
    `index.html` included, is `no-cache`.
  - No identity check for frontend files (`access.check_request` already
    skips non-API paths; unchanged).

Out of scope:
- Anything in `frontend/` (TASK-276); `access.py`, API routes, schemas,
  `requirements*.txt`; Apache and the release scripts (TASK-273, TASK-274).

Likely files:
- `marcedit_web/api/static.py`, `marcedit_web/api/__init__.py`,
  `tests/api/test_static.py`

Acceptance tests (one test module; static cases run in proxy mode with no
identity headers, so they also show frontend files need no sign-in):
- With `MARCEDIT_WEB_FRONTEND_DIST` set to a test folder (`index.html`,
  `assets/app-abc123.js`, `favicon.ico`): `/`, `/admin` and `/apiary` return
  `index.html` with `no-cache`, no marker; the asset loads with the immutable
  header, no marker; `favicon.ico` is `no-cache`; `/static/x` returns
  `index.html`. Why: deep links and reloads must open the app, and only
  hashed files may be cached for good.
- A missing `/assets/x.js`, `/api`, `/api/other` and an unknown
  `/api/v1/...` (approved user) are JSON 404s with the marker and `no-store`;
  `GET` on a POST-only admin route is still 405; `POST /admin` is never
  `index.html`; `HEAD /` has the page headers and an empty body. Why: the
  client (TASK-271) reads the marker to tell an API answer from a sign-in
  page, so a missing script or API path must never be HTML.
- `../`, `%2e%2e/`, `..%2f` and an absolute path never return the bytes of a
  file placed next to the folder (one parametrized test). Why: the folder sits
  beside the code and `.env`.
- Folder missing, and folder with an asset but no `index.html` (both set
  explicitly to a `tmp_path`): the app starts, `/api/v1/health` works, `/` and
  the asset are JSON 404s. Why: the API gates run without a build, and a half
  copied build must not serve anything.
- CSP and `nosniff` are on a served file and on the 404 (in the cases above).

Verification:
- Worker (sandbox): `.venv/bin/python -m pytest -q tests/api`.
- Runner (`host_gates`): full suite in `marcedit-web:r1`, API tests in
  `python:3.9-slim` without Streamlit, deploy-file tests.

Handoff:
- Head 8c5b3cb, merged 2026-11-30. `static.py` serves the build from a NotFound
  handler; header split on a served-file flag. Gates: tests/api 90 passed;
  full suite 2862 passed / 35 skipped; API on python:3.9-slim 90 passed;
  deploy files 45 passed. Private handoff: coordination handoffs/TASK-270.md.

Review:
- Orchestrator: matches the ticket, 3 files, 5 tests (19 cases), no existing
  test changed. Served TASK-276's build under waitress at /marcedit-next/:
  deep link, assets, headers and the marked 404 all correct.
- `/marcedit-next` without the trailing slash renders blank: Apache redirect in
  TASK-274.
