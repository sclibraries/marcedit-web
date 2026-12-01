Title: React shell and frontend toolchain

Status: Completed
Size: M
Tier: major — new dependencies (approved with the R1 plan, owner 2026-11-24; plan-checked as TASK-270, runs/TASK-270/01-verify.*)
Milestone: M2 — R1
Base: the local `main` commit that adds this ticket
Branch: codex/TASK-276
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only; quoted in the prompt)
Split from the first TASK-270; Flask serving the build is TASK-270.

Why:
- Gives every later screen one place to live: build, types, tests, layout.

Scope:
- `frontend/`: React, TypeScript, Vite, Tailwind, React Router, Vitest with
  Testing Library and jsdom, json-schema-to-typescript. Exact versions in
  `package.json` (no `^`/`~`), `"engines": {"node": ">=24"}` (the gate and CI use Node 24; the Mac has a newer one). Create
  `package-lock.json` once with `npm install` from a folder with no
  `node_modules`, then prove it with `npm ci`; a missing lockfile means the
  ticket isn't done. shadcn/ui is not added yet: it comes with the first
  screen that uses a component (TASK-271/272).
- `package.json` scripts, exactly: `dev`, `build`, `typecheck`, `types`,
  `types:check`, `test` (`vitest run`, never watch).
- Vite: `base: '/marcedit-next/'`, `build.assetsInlineLimit: 0` (the CSP has
  no `data:`), no `public/assets/` folder (only hashed files may live in
  `dist/assets/`), no external fonts or CDN URLs. Dev server on a fixed port
  (5173, `strictPort`), proxying `/marcedit-next/api/` to
  `http://127.0.0.1:8503` unchanged.
- Types: `types` runs json-schema-to-typescript over
  `../marcedit_web/schemas/api/*.schema.json` into `src/api/generated/` (its
  own one-file-per-schema layout and its names, committed). `types:check`
  generates into a temporary folder and compares the whole folder byte for
  byte, added and removed files included, with no git; it reads nothing
  outside `frontend/` and `marcedit_web/schemas/api/` (the runner's gate has
  only those two trees).
- Shell: narrow sidebar with the product name "Smith Metadata Studio" and a
  Home link, a Home page with one line of text, and the signed-in email. The
  email comes from one `fetch(import.meta.env.BASE_URL + 'api/v1/me',
  {redirect: 'manual', cache: 'no-store', credentials: 'same-origin'})`, shown
  only for a 200 with `X-MarcEdit-Api: 1` and a JSON body with an `email`;
  on anything else the email is left out and Home still works (API client and
  access screens are TASK-271). An unknown route shows "Page not found" with
  the Home link, inside the shell. Visible keyboard focus. Only links that
  work are shown.
- `.gitignore`: `frontend/node_modules/` (`dist/` is already ignored).
- CI job `frontend` in `.github/workflows/test.yml`: `node:24-slim`,
  `working-directory: frontend`, `npm ci`, then the four scripts with no
  `--if-present`.
- `frontend/README.md`: a runnable local example: the API with a fresh
  absolute `MARCEDIT_WEB_DATA_ROOT`, a synthetic `MARCEDIT_WEB_DEV_USER`
  (`.invalid`), `MARCEDIT_WEB_PUBLIC_URL=http://localhost:5173/marcedit-next/`
  (the browser's origin, or later changes fail the Origin check) and
  `MARCEDIT_WEB_PORT=8503`; then `npm run dev`; and how to build for Flask.

Out of scope:
- Session expiry, access screens, API client (TASK-271); Admin page
  (TASK-272); jobs; dark mode; Python code (TASK-270).

Likely files:
- `frontend/**`, `.github/workflows/test.yml`, `.gitignore`

Acceptance tests:
- One shell test (jsdom), mocked `fetch`: a marked 200 from `/me` for an
  approved cataloger shows the email, the request URL is
  `/marcedit-next/api/v1/me` with the options above, and the sidebar has only
  Home; an unmarked or failed answer leaves the email out and Home shown; an
  unknown route shows "Page not found". Why: the shell must never show an
  identity it didn't get from the API.
- Changing a generated type (e.g. a role enum member in a scratch copy of the
  schemas) fails `types:check`; the real schemas pass. Checked by the worker
  once, said how in the handoff; no test file for it.
- `npm ci` then `typecheck`, `types:check`, `test`, `build` pass in
  `node:24-slim` from `git archive` of `frontend` and
  `marcedit_web/schemas/api` only.
- After install and build, `git status` shows nothing new.
- The orchestrator opens the build in a browser, served by the API under
  waitress at `http://localhost:8503/marcedit-next/` (once TASK-270 is
  merged): no console errors (CSP), assets from the prefixed path, the email
  shown, a reload on a deep link opens the app, focus visible, usable at
  1280 px.

Verification:
- Worker (sandbox): in `frontend/`:
  `npm ci && npm run typecheck && npm run types:check && npm test && npm run build`.
- Runner (`host_gates`): the frontend gate in `node:24-slim`, plus the Python
  gates.

Plan:
1. Toolchain, scripts, lockfile.
2. Types from schemas, drift check.
3. Shell and its one test.
4. CI job, README, `.gitignore`.

Handoff:
- Head 3dc4427 (build c593b88 + fix round 1), merged 2026-12-01. Gates on the
  merge with main (7cb0d46): full suite 2862 passed / 35 skipped; API on
  python:3.9-slim 90 passed; deploy files 45 passed; frontend in node:24-slim
  (npm ci, typecheck, types:check, test, build). Private handoffs:
  coordination handoffs/TASK-276.md, TASK-276-fr1.md.

Review:
- Orchestrator: matches the ticket; browser check under waitress (deep link,
  CSP, prefixed assets, email, focus, 1280 px) passed.
- Code review (Astra + Fable): one BLOCKING confirmed (no marked non-200 case
  in the test), fixed in round 1 with the no-slash basename and README venv
  steps. Rejected: generated file names (`me.ts`), out-of-tree `$ref` (none
  exist). Note for TASK-271/272: hand-written CSS is unlayered and will beat
  Tailwind utilities.
