Title: Apache snippet for the second service, checked on a real Apache

Status: Completed
Size: M
Tier: major — auth: decides which identity reaches the app
Milestone: M2 — R1
Base: 0c39956
Branch: codex/TASK-283
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Identity and access", "Host acceptance" 2
After: TASK-274 (split from it 2026-12-04 after its plan check; findings 11–15, 21 in marcedit-web-coordination/runs/TASK-274/findings.md)

Why:
- Only the signed-in person's identity may reach the app, and nothing under
  `/marcedit-next/` may be reachable without sign-in.

Scope:
- `deploy/next/marcedit-next.conf.snippet` (into the existing :443 vhost):
  `<Location /marcedit-next>` with `AuthType shibboleth`,
  `ShibRequestSetting requireSession 1`, `Require shib-session`;
  `RequestHeader set X-MarcEdit-User "expr=%{REMOTE_USER}"`;
  `Include /etc/httpd/marcedit-next-attestation.conf`; then `ProxyPass` /
  `ProxyPassReverse /marcedit-next/ http://127.0.0.1:8503/marcedit-next/`.
  Plain `set`, no `early`, no websocket rule (contract "Identity and access").
- `deploy/next/marcedit-next-attestation.conf.example`: the
  `RequestHeader set X-MarcEdit-Proxy-Attestation "REPLACE_WITH_SECRET"` line
  and its install steps, as `deploy/marcedit-web-attestation.conf.example`
  (the same secret goes in `/etc/marcedit-next.env`).
- `tests/fixtures/next-apache/check.sh` and its Apache test config beside it
  (runner only; under `tests/` so it isn't in the release archive):
  - Starts the real API from `git archive HEAD` in `python:3.9-slim`
    (`requirements-api.txt` from PyPI; `MARCEDIT_WEB_PROD=1`, a random 64-hex
    secret made for the run, `MARCEDIT_WEB_PUBLIC_URL=https://libtools2.example.invalid/marcedit-next/`,
    a temporary `MARCEDIT_WEB_DATA_ROOT`), and waits for `/health` on
    loopback with a time limit.
  - Starts `httpd:2.4` in the same network namespace (`--network container:<app>`,
    so the snippet's `127.0.0.1:8503` is used unchanged), with the shipped
    snippet, its three Shibboleth lines replaced by basic sign-in (the
    script fails unless it finds exactly those three lines), and the
    attestation file made from the shipped example by replacing its
    placeholder with the run's secret at the snippet's `Include` path.
  - Runs `apachectl configtest`, then its client with `docker exec` in the
    app container (Python `http.client`, which can send a header twice).
  - Unique container names; a `trap` removes them on every exit; on failure
    it prints the containers' logs.
- `codex-run.conf` (orchestrator): host_gates runs `tests/fixtures/next-apache/check.sh`.

Out of scope:
- The ITS guide (TASK-284); production's snippet; app changes.

Likely files:
- `deploy/next/marcedit-next.conf.snippet`, `deploy/next/marcedit-next-attestation.conf.example`
- `tests/fixtures/next-apache/check.sh`, `tests/fixtures/next-apache/httpd-test.conf` (new folder: the real-Apache check)
- `tests/test_next_units.py` only if a static check is needed that `check.sh` doesn't give

Acceptance tests (all in `check.sh`, run by the runner; output pasted in the review):
- `apachectl configtest` passes with the shipped snippet and attestation example.
- Signed in as `cataloger@example.invalid`, `GET /marcedit-next/api/v1/me`
  answers JSON whose `email` field is exactly that address, both plainly and
  with a forged `X-MarcEdit-User`, the header sent twice, `X_MarcEdit_User`
  and a forged `X-MarcEdit-Proxy-Attestation` in one request. Why: forged
  identity never replaces the real one.
- Without sign-in, `GET /marcedit-next/api/v1/admin/access` and
  `GET /marcedit-next/` answer 401 with `WWW-Authenticate: Basic`, and the
  app's audit table has no new row (an anonymous API request that reached
  the app writes one: `api/access.py:43`). Why: nothing reaches the app
  without sign-in, frontend included.
- A broken snippet fails the script: the orchestrator reruns it once with
  the `RequestHeader set X-MarcEdit-User` line removed and sees it fail.

Verification:
- Worker (sandbox): `bash -n tests/fixtures/next-apache/check.sh` (no Docker in the sandbox).
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests, the Apache check, the frontend.

Plan:
1. Snippet and attestation example.
2. `check.sh`: app container and readiness, Apache container, cleanup.
3. The client checks.

Handoff:
- Head 192e6e8 (build 4362b92, auto fix 2a2a94d, fix round 1). Gates: full suite 2914 passed / 45 skipped, API 94, deploy 55, Apache check 13/13, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-283.md, -fr1.md.

Review:
- Orchestrator, 2026-12-07: code read; snippet and attestation example match the ticket. Code review (Astra, Neon) BLOCKING: configtest used `apachectl configtest -f`, which ignores `-f` and tested the image's default config; fixed in fr1 with `httpd -t -f`, plus one combined forged-header request, single mount list and audit count, exact Basic scheme. TRACE secret-leak finding disproved on httpd 2.4.71. Negative controls on 192e6e8: invalid directive fails configtest; X-MarcEdit-User line removed fails signed-in /me. Notes for TASK-284/275: bare /marcedit-next 404s after sign-in; Basic stand-in vs mod_shib in the real vhost. Merged 25ba687.
