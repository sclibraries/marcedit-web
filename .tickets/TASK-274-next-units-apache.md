Title: Service unit, sudoers and watchdog for the second service

Status: Completed
Size: S
Tier: major — deploy
Milestone: M2 — R1
Base: cbd7eb1
Branch: codex/TASK-274
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Configuration", "Deploying"
After: TASK-282. Split 2026-12-04 after its plan check (findings: marcedit-web-coordination/runs/TASK-274/findings.md) into this ticket, TASK-283 (Apache) and TASK-284 (ITS guide). The scripts call exactly `sudo -n /bin/systemctl stop|start marcedit-next.service` (`scripts/next/service.sh:6,10`) and probe `http://127.0.0.1:8503/marcedit-next/api/v1/health` (`service.sh:3`). Owner, 2026-12-04: the environment file is `/etc/marcedit-next.env`, root 0600 (decision `2026-12-04-next-env-file-location.md`).

Why:
- ITS needs exact files to install the second service, and the service must
  not be able to reach production (`/var/www/html/marcedit-web`, the
  `marcedit` user or its units).

Scope:
- `deploy/next/marcedit-next.service`: `User=marcedit-next`,
  `Group=marcedit-next`, `WorkingDirectory=/opt/marcedit-next/current`,
  `EnvironmentFile=/etc/marcedit-next.env`,
  `ExecStart=/opt/marcedit-next/current/.venv/bin/python -m marcedit_web.api`
  (waitress binds 127.0.0.1, port 8503 by default: `marcedit_web/api/__main__.py`,
  `api/__init__.py:157`), `NoNewPrivileges=true`, `ProtectSystem=strict`,
  `ProtectHome=true`, `PrivateTmp=true`, `ReadWritePaths=/opt/marcedit-next/data`
  only, `InaccessiblePaths=-/var/www/html/marcedit-web`, `Restart=on-failure`,
  `RestartSec=5`, `[Install] WantedBy=multi-user.target` (ITS enables it so
  it starts at boot; the first deploy starts it).
- `deploy/next/marcedit-next.env.example`: `MARCEDIT_WEB_DATA_ROOT=/opt/marcedit-next/data`,
  `MARCEDIT_WEB_PUBLIC_URL=https://libtools2.smith.edu/marcedit-next/`,
  `MARCEDIT_WEB_PROD=1`, a placeholder `MARCEDIT_WEB_PROXY_SECRET` with the
  `openssl rand -hex 32` step, `MARCEDIT_WEB_ADMIN_EMAILS` (a placeholder
  email: without it nobody can approve the first cataloger, `lib/db.py:98`,
  `lib/authz.py:76`), and no host or port setting. Header comment: installed
  as `/etc/marcedit-next.env`, root, 0600.
- `deploy/next/marcedit-next.sudoers` (installed as `/etc/sudoers.d/marcedit-next`:
  sudo skips names with a dot): `marcedit-next ALL=(root) NOPASSWD: /bin/systemctl stop marcedit-next.service`,
  the same for `start`, and `roconnell ALL=(marcedit-next) NOPASSWD: ALL`
  (the deployer, as `deploy/marcedit.sudoers:17`). No restart: nothing calls it.
- Watchdog: `deploy/next/marcedit-next-watchdog.sh` (`#!/bin/sh`, POSIX; ITS
  installs it root-owned at `/usr/local/libexec/marcedit-next-watchdog`,
  outside `/opt/marcedit-next`, so the service user can't change what root
  runs). Up to three probes, `curl -q -sS -o /dev/null -m 10 -w '%{http_code}'`
  on the health URL, `sleep 10` between them; a probe passes only when curl
  exits 0 and prints 200 (as `service.sh` `check_health`); after three
  failures it prints the last code and runs `systemctl try-restart
  marcedit-next.service` once. No `is-active` check: `try-restart` does
  nothing to a stopped service. `deploy/next/marcedit-next-watchdog.service`
  (oneshot, root, `ExecStart=/usr/local/libexec/marcedit-next-watchdog`) and
  `.timer` (`OnBootSec=2min`, `OnUnitActiveSec=2min`, `WantedBy=timers.target`,
  as `deploy/marcedit-web-watchdog.timer`).

Out of scope:
- Apache (TASK-283), the ITS guide (TASK-284), the worker unit (R3),
  switchover, existing deploy files and their tests, `scripts/next/`.

Likely files:
- `deploy/next/marcedit-next.service`, `deploy/next/marcedit-next.env.example`,
  `deploy/next/marcedit-next.sudoers`, `deploy/next/marcedit-next-watchdog.sh`,
  `deploy/next/marcedit-next-watchdog.service`, `deploy/next/marcedit-next-watchdog.timer`
  (new folder: the second service's deploy files)
- `tests/test_next_units.py` (host): read files through a helper that skips
  only when `deploy/` is absent (the full suite's image has none) and fails
  when one file is missing, as `_deploy_file` in `tests/test_deploy_units.py:374`.

Acceptance tests:
- Unit (one test): `User`, `WorkingDirectory`, `EnvironmentFile`,
  `ExecStart` exactly as above; `ReadWritePaths` is exactly the folder the
  env example's `MARCEDIT_WEB_DATA_ROOT` names; `InaccessiblePaths`,
  `ProtectSystem=strict`, `NoNewPrivileges`, `ProtectHome`, `PrivateTmp`,
  `Restart=on-failure` and `WantedBy=multi-user.target` present; neither the
  unit nor the env example sets `MARCEDIT_WEB_PORT` or a host; the example
  sets `MARCEDIT_WEB_ADMIN_EMAILS`. Why: the service writes only its own
  data, can't reach production, stays on loopback, starts at boot, and has a
  first admin. (Whether it really starts is TASK-275's host check.)
- Sudoers (one test): the only non-comment lines are the three above. Why:
  the service user controls nothing but its own unit.
- Watchdog (one parametrized test; stand-ins for `curl`, `systemctl` and
  `sleep` first on `PATH` record their arguments): three 503s → one
  `try-restart marcedit-next.service`; three refused connections (curl
  exits 7, prints `000`) → the same; a 200 on the second probe → no
  `systemctl` call. Every case asserts curl got the health URL and `-m 10`,
  and `sleep 10` ran between probes. The same test (or one more) asserts
  the service runs `/usr/local/libexec/marcedit-next-watchdog` and the timer
  has `OnUnitActiveSec=2min` and `WantedBy=timers.target`. Why: a stuck
  service is restarted, a stopped one stays stopped, a passing one is left
  alone.

Verification:
- Worker (sandbox): `.venv/bin/python -m pytest -q -ra tests/test_next_units.py && bash -n deploy/next/marcedit-next-watchdog.sh`
- Runner (`host_gates`): the full suite, the API tests, the host deploy-file
  tests (now with `tests/test_next_units.py`), the frontend.

Plan:
- (S)

Handoff:
- Head bcfe37f (build 515aa13 + fix round 1). Gates: full suite 2914 passed / 45 skipped, API 94, deploy 55, frontend 55. Private handoff: marcedit-web-coordination/handoffs/TASK-274.md, -fr1.md.

Review:
- Orchestrator, 2026-12-07: code read. Code review (Astra) BLOCKING: 8 of 12 fixed in fr1 (unit refuses a symlinked data dir, watchdog probe skips proxies and checks curl's exit, section-aware unit tests, stricter sudoers and curl-argument tests); 4 declined (loopback reach of 8501 needs production's secret, missing curl, failures spanning a deploy, test wording/helper notes). Neon unavailable (quota); fr1 not re-reviewed. Merged 6f6482d.
