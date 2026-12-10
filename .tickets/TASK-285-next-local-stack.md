Title: Local OrbStack stack for the new app (API, frontend, Apache stand-in)

Status: Completed
Size: M
Tier: normal — local tooling only; no app, production or deploy file changes
Milestone: M2 — R1
Base: f6dc93b (scope amended 3c84de9: HTTPS)
Branch: codex/TASK-285

Why:
- The owner tests every milestone locally in OrbStack before anything goes
  to libtools2 (decision 2026-12-10; libtools2 waits until after the R5
  checkpoint). Today the only local run of the new app is TASK-283's check,
  which starts it, tests it once and tears it down. From R2 on, each
  milestone is tried on this stack.

Scope:
- `docker-compose.next.yml` at the repo root, beside the existing compose
  files, with three services:
  - `frontend` (`node:24-slim`): `npm ci && npm run build` in `frontend/`,
    leaving `frontend/dist`, then exits.
  - `api` (`python:3.9-slim`): installs `requirements-api.txt`, runs
    `python -m marcedit_web.api` with the settings production's env file
    uses (`deploy/next/marcedit-next.env.example`): `MARCEDIT_WEB_PROD=1`,
    `MARCEDIT_WEB_PUBLIC_URL=https://localhost:8443/marcedit-next/`,
    `MARCEDIT_WEB_DATA_ROOT` on a named volume,
    `MARCEDIT_WEB_ADMIN_EMAILS=admin@example.invalid`, and the proxy secret
    from the generated local file. Starts after `frontend` completes.
  - `httpd` (`httpd:2.4`): the real `deploy/next/marcedit-next.conf.snippet`
    with the Basic-auth stand-in TASK-283's check uses, and
    `tests/fixtures/next-apache/httpd-test.conf`. The snippet proxies to
    `127.0.0.1:8503`, so `httpd` shares the `api` service's network
    (`network_mode: service:api`), as the check does with
    `--network container:`. Production mode requires an HTTPS public URL,
    so `httpd` serves HTTPS on 8443 with a self-signed certificate:
    `scripts/next/local-httpd.conf` includes
    `tests/fixtures/next-apache/httpd-test.conf` and adds `mod_ssl`,
    `mod_socache_shmcb`, `Listen 8443` and an SSL virtual host. Port 8443
    is published on `127.0.0.1` only; 8080 and 8503 are not published.
- `scripts/next/local-stack.sh up|down`:
  - `up` writes `.local/next/` (gitignored, rewritten on every `up`): a
    fresh secret (`openssl rand -hex 32`, file mode 0600, never printed),
    a self-signed certificate and key for `localhost` and `127.0.0.1`
    (`openssl req -x509`), the filled attestation file, the Basic-auth snippet, and an htpasswd
    file with two users, `admin@example.invalid` and
    `cataloger@example.invalid`, password `local-password`. Then
    `docker compose -f docker-compose.next.yml -p marcedit-next-local up -d`,
    waits for `/marcedit-next/api/v1/health` through `httpd`, and prints
    the URL and the two logins.
  - `down` runs `compose down` and keeps the data volume.
  - The project name and host port come from `COMPOSE_PROJECT_NAME`
    (default `marcedit-next-local`) and `MARCEDIT_NEXT_LOCAL_PORT`
    (default 8443; `MARCEDIT_WEB_PUBLIC_URL` follows it), so the smoke gate
    can run while the owner's stack is up.
- Move the snippet-to-Basic-auth transform and the attestation fill out of
  `tests/fixtures/next-apache/check.sh` into `scripts/next/local-apache.sh`,
  sourced by both scripts, so the rule lives in one place. The check's
  behavior doesn't change.
- `tests/fixtures/next-local/check.sh`: the smoke gate (acceptance tests
  1–4). Like the Apache check, it extracts `git archive HEAD` into a
  `mktemp -d` folder and runs `local-stack.sh up` there with its own
  project name and a free port (so it never touches the owner's
  `marcedit-next-local` stack), and removes its containers, volume and
  folder on every exit.
- `.gitignore`: `.local/`. `README.md` "Local development": up to 6 lines
  on `local-stack.sh up|down`, the URL, the logins, and
  `docker compose -p marcedit-next-local down -v` to wipe the data.

Out of scope:
- App code (`marcedit_web/`, `frontend/src/`), `deploy/next/`, the other
  `scripts/next/` files, the existing compose files.
- Real Shibboleth emulation, hot reload or dev servers, a custom image.

Likely files:
- `docker-compose.next.yml` (new)
- `scripts/next/local-stack.sh` (new), `scripts/next/local-apache.sh` (new),
  `scripts/next/local-httpd.conf` (new)
- `tests/fixtures/next-local/check.sh` (new folder: the local stack's
  smoke gate, beside `next-apache/`)
- `tests/fixtures/next-apache/check.sh`
- `.gitignore`, `README.md`

Acceptance tests:
1. After `up` on a clean tree, signing in through `httpd` at
   `https://localhost:8443/marcedit-next/` as `admin@example.invalid` serves
   the frontend's `index.html`, and `/marcedit-next/api/v1/me` returns that
   email with the admin role. This proves the whole chain (Apache sign-in,
   attestation, API, built frontend) works as it will on libtools2.
2. `cataloger@example.invalid` signs in and `/me` returns that email
   without the admin role, so the access gate can be tried with a second
   person (R2 needs two users to share a job).
3. From the host, ports 8503 and 8080 refuse connections and 8443 is
   bound only on `127.0.0.1`. Only Apache may set the user header, as on libtools2.
4. The data survives `down` then `up`: an `audit_events` row written
   before (an anonymous direct request inside the `api` container, as the
   Apache check does) is still counted after. The owner tests across days.
5. `tests/fixtures/next-apache/check.sh` passes unchanged in behavior
   after the move to `local-apache.sh`.

Verification:
- Worker (sandbox): `bash -n` on the four scripts. Docker is not available
  to you; don't try it.
- Runner (`host_gates`): the full suite, the API tests,
  `tests/fixtures/next-apache/check.sh` and the new
  `tests/fixtures/next-local/check.sh`.

Plan:
1. Move the two transforms into `scripts/next/local-apache.sh` as
   functions; source it from `check.sh`.
2. Write `docker-compose.next.yml`, then `local-stack.sh` using those
   functions.
3. Write `tests/fixtures/next-local/check.sh` reusing `check.sh`'s shape
   (`check` helper, `mktemp -d`, cleanup trap); `.gitignore`, `README.md`.

Handoff:
- Head 6cd0b6d. Host gates passed: full suite, API, deploy files, Apache check, new local-stack check, frontend. Private handoffs: marcedit-web-coordination/handoffs/TASK-285*.md.

Review:
- Worker stopped on the ticket's http:// URL (production mode requires HTTPS); answered with a self-signed local HTTPS vhost, no app change. Auto fix round replaced a whole-host port check with `docker port` checks on the stack. Follow-up: gitignore `frontend/dist/` in the first R2 frontend ticket. Owner OK 2026-12-10; merged.
