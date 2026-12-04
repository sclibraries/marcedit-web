Title: Units, Apache and watchdog for the second service

Status: Todo
Size: M
Tier: major — deploy
Milestone: M2 — R1
Base: the local `main` commit that marks this ticket Ready
Branch: codex/TASK-274
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Identity and access", "Deploying", "Host acceptance"
After: TASK-282. The scripts call exactly `sudo -n /bin/systemctl stop|start marcedit-next.service` (`scripts/next/service.sh:6,10`) and probe `http://127.0.0.1:8503/marcedit-next/api/v1/health` (`service.sh:3`); `check_host` refuses any user but `marcedit-next` (`common.sh:53`).

Why:
- ITS needs exact files and steps to install the second service once, and the
  service must not be able to reach production (`/var/www/html/marcedit-web`,
  the `marcedit` user or its units).

Scope:
- `deploy/next/marcedit-next.service`: `User=marcedit-next`,
  `WorkingDirectory=/opt/marcedit-next/current`,
  `EnvironmentFile=/opt/marcedit-next/.env`,
  `ExecStart=/opt/marcedit-next/current/.venv/bin/python -m marcedit_web.api`
  (waitress already binds 127.0.0.1, port 8503 by default:
  `marcedit_web/api/__main__.py`, `api/__init__.py:157`), `NoNewPrivileges`,
  `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`,
  `ReadWritePaths=/opt/marcedit-next/data` only,
  `InaccessiblePaths=-/var/www/html/marcedit-web`, `Restart=on-failure`.
- `deploy/next/marcedit-next.env.example`: `MARCEDIT_WEB_DATA_ROOT=/opt/marcedit-next/data`,
  `MARCEDIT_WEB_PUBLIC_URL=https://libtools2.smith.edu/marcedit-next/`,
  `MARCEDIT_WEB_PROD=1`, a placeholder `MARCEDIT_WEB_PROXY_SECRET` (with the
  `openssl rand -hex 32` step), and no host or port setting.
- `deploy/next/marcedit-next.sudoers`: `marcedit-next` may run exactly
  `/bin/systemctl stop marcedit-next.service` and
  `/bin/systemctl start marcedit-next.service` as root, and the named deployer
  (`roconnell`, as in `deploy/marcedit.sudoers`) may run commands as
  `marcedit-next`. No restart: the scripts don't call it and the watchdog
  runs as root.
- Watchdog: `deploy/next/marcedit-next-watchdog.sh` (ITS installs it
  root-owned at `/usr/local/libexec/marcedit-next-watchdog`, outside
  `/opt/marcedit-next`, so the service user can't change what root runs),
  `deploy/next/marcedit-next-watchdog.service` (oneshot, root, runs that
  path) and `.timer` (every 2 minutes, as `deploy/marcedit-web-watchdog.timer`).
  The script probes the health URL up to three times, `curl -sS -o /dev/null
  -m 10 -w '%{http_code}'`, 10 s apart; any 200 exits 0; after three non-200
  answers (refused connections included) it runs `systemctl try-restart
  marcedit-next.service` once and prints why. No `is-active` check:
  `try-restart` does nothing to a stopped service (contract "Deploying").
- `deploy/next/marcedit-next.conf.snippet` (into the existing :443 vhost):
  `<Location /marcedit-next>` with `AuthType shibboleth`,
  `ShibRequestSetting requireSession 1`, `Require shib-session`;
  `RequestHeader set X-MarcEdit-User "expr=%{REMOTE_USER}"`; `Include
  /etc/httpd/marcedit-next-attestation.conf`; then `ProxyPass` /
  `ProxyPassReverse /marcedit-next/ http://127.0.0.1:8503/marcedit-next/`.
  Plain `set`, no `early`, no websocket rule (contract "Identity and access").
- `deploy/next/marcedit-next-attestation.conf.example`: the
  `RequestHeader set X-MarcEdit-Proxy-Attestation` line and its install
  steps, as `deploy/marcedit-web-attestation.conf.example`.
- `scripts/next/check-apache.sh`: the real-Apache check. It starts the real
  API from `git archive HEAD` in `python:3.9-slim` (`requirements-api.txt`
  from PyPI; PROD on with a random 64-hex secret made for the run; a temporary
  data root), then `httpd:2.4` in the same network namespace
  (`--network container:<app>`, so the snippet's `127.0.0.1:8503` is used
  unchanged), with the snippet's three Shibboleth lines replaced by basic
  sign-in (the script fails if it doesn't find exactly those lines) and the
  attestation include pointed at a file holding the run's secret. It prints
  each check and exits non-zero if one fails; it removes its containers on
  exit. Its test config goes in `tests/fixtures/next-apache/`.
- `docs/next-service.md`: for ITS, in order, as root: create the
  `marcedit-next` user (no shell login, in no shared group) and
  `/opt/marcedit-next` (0750) with `data/`, `backups/` (0700) and `incoming/`
  (0700, where the deployer puts archives), `.env` (0600) from the example;
  SELinux check (`getenforce`, `getsebool httpd_can_network_connect`); install
  the sudoers file after `visudo -cf`; install the units and the watchdog
  script, `systemctl daemon-reload`, enable the timer; install the Apache
  snippet and attestation file, `apachectl configtest`, reload. Then, for the
  deployer: copy `marcedit-next-<sha>.tar.gz` and its `.sha256` into
  `incoming/`, unpack the scripts there, run `sudo -u marcedit-next
  …/scripts/next/deploy.sh <archive>` (the first deploy starts the service),
  `rollback.sh <backup>`, and where to look (`journalctl -u marcedit-next`).
  Removal (ITS): stop and disable the units and timer, remove them, the
  Apache snippet, the sudoers file, `/opt/marcedit-next` and the user.

Out of scope:
- The worker unit (R3), switchover, existing deploy files and their tests,
  the scripts in `scripts/next/` other than the new check.

Likely files:
- `deploy/next/marcedit-next.service`, `deploy/next/marcedit-next.env.example`,
  `deploy/next/marcedit-next.sudoers`, `deploy/next/marcedit-next-watchdog.sh`,
  `deploy/next/marcedit-next-watchdog.service`, `deploy/next/marcedit-next-watchdog.timer`,
  `deploy/next/marcedit-next.conf.snippet`, `deploy/next/marcedit-next-attestation.conf.example`
  (new folder: the second service's deploy files)
- `scripts/next/check-apache.sh`, `tests/fixtures/next-apache/` (new folder: its Apache test config)
- `docs/next-service.md`
- `tests/test_next_units.py` (host; `tests/test_next_deploy.py` is Linux-only)

Acceptance tests:
- Unit (one test): runs as `marcedit-next` from `current/.venv/bin/python -m
  marcedit_web.api`; `ReadWritePaths` is exactly the data folder the env
  example's `MARCEDIT_WEB_DATA_ROOT` names; `InaccessiblePaths` covers
  `/var/www/html/marcedit-web`; `ProtectSystem=strict`; neither the unit nor
  the env example sets a host or port. Why: the service writes only its own
  data, can't reach production, and stays on loopback.
- Sudoers (one test): the only rules are the two `systemctl` commands for
  `marcedit-next` and the deployer line. Why: the service user can't control
  anything but its own unit.
- Watchdog (one parametrized test, stand-in `curl`, `systemctl` and `sleep`
  on `PATH`): three 503s → one `systemctl try-restart marcedit-next.service`;
  three refused connections (`000`) → the same; a 200 on the second try →
  no `systemctl` call. The service file runs
  `/usr/local/libexec/marcedit-next-watchdog`. Why: a stuck service is
  restarted, a stopped one stays stopped, a passing one is left alone.
- `scripts/next/check-apache.sh`, run by the runner: `apachectl configtest`
  passes; signed in as `cataloger@example.invalid`, `/marcedit-next/api/v1/me`
  shows that email, also when the request also sends a forged
  `X-MarcEdit-User`, a second `X-MarcEdit-User`, `X_MarcEdit_User` and a forged
  attestation; without sign-in Apache answers 401 with `WWW-Authenticate:
  Basic` (the app's own 401 doesn't send it, so the request never reached
  the app). Why: only the signed-in person's identity reaches the app.
- The document's root steps run in order on a clean machine, none assuming a
  later one; the orchestrator reads it as ITS would.

Verification:
- Worker (sandbox): `.venv/bin/python -m pytest -q -ra tests/test_next_units.py`;
  `bash -n scripts/next/check-apache.sh deploy/next/marcedit-next-watchdog.sh`.
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests (now with `tests/test_next_units.py`), `scripts/next/check-apache.sh`,
  and the frontend.

Plan:
1. Unit, env example, sudoers; their tests.
2. Watchdog script, service and timer; its test.
3. Apache snippet, attestation example, `check-apache.sh` and its fixture.
4. `docs/next-service.md`.

Handoff:
-

Review:
-
