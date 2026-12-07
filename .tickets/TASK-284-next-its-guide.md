Title: ITS install, deploy and removal guide for the second service

Status: Completed
Size: S
Tier: major — deploy: the root steps ITS runs on libtools2
Milestone: M2 — R1
Base: d81719b
Branch: codex/TASK-284
Contract: docs/superpowers/specs/2026-11-24-r1-sign-in-second-service.md (local-only), "Service", "Deploying", "Host acceptance"
After: TASK-283 (split from TASK-274 2026-12-04 after its plan check; findings 2–5, 7, 8, 10, 20 in marcedit-web-coordination/runs/TASK-274/findings.md)

Why:
- ITS installs the second service once as root, and the owner deploys and
  rolls back without ITS; every step must work in order on a clean machine.

Scope:
- `docs/next-service.md`, in order:
  1. Get the files: `deploy/next/` from the public repository at a named
     commit (they aren't in the release archive).
  2. As root: user `marcedit-next` (system user, no login shell, in no shared
     group); `/opt/marcedit-next` 0750, `data/`, `backups/` and `incoming/`
     0700, all owned `marcedit-next:marcedit-next`; `/etc/marcedit-next.env`
     root 0600 from the example (secret, admin email).
  3. SELinux (`getenforce`): label of `/usr/local/libexec/marcedit-next-watchdog`
     after install (`restorecon`, `ls -Z`), `httpd_can_network_connect` on,
     and what to read if something is denied (`ausearch -m avc -ts recent`).
  4. Sudoers: `visudo -cf`, then install as `/etc/sudoers.d/marcedit-next`
     (no dot), 0440 root.
  5. Units and watchdog: install, `systemctl daemon-reload`, `systemctl
     enable marcedit-next.service` (not started: no release yet),
     `systemctl enable --now marcedit-next-watchdog.timer`.
  6. Deployer, first release: copy `marcedit-next-<sha>.tar.gz` and its
     `.sha256` to `/tmp`; `sudo -u marcedit-next` copy them into `incoming/`,
     `sha256sum -c` there before unpacking anything, unpack, run
     `sudo -u marcedit-next incoming/marcedit-next-<sha>/scripts/next/deploy.sh incoming/marcedit-next-<sha>.tar.gz`
     (match the paths deploy.sh really takes); check `/health` on loopback.
  7. As root, after a release answers: Apache snippet into the :443 vhost and
     the attestation file (same secret as the env file), `apachectl
     configtest`, reload; sign in at `/marcedit-next/`
     (with the trailing slash: bare `/marcedit-next` answers 404 after sign-in,
     TASK-283 review). Install the example first, then put the secret in the
     installed copy only, never in the checked-out example (TASK-283 review).
  8. Deployer, later: deploy (an installed SHA can't be deployed again; roll
     forward with a new SHA), `rollback.sh <backup name>` (a name in
     `backups/`, not a path; the first deploy makes no backup, so there is
     nothing to roll back to until the second), `journalctl -u marcedit-next`.
  9. Production unchanged: the TASK-275 host acceptance step 1 checks
     (as `marcedit-next`, outside systemd, production's database, `.env` and
     `data/` can't be read or written).
  10. Removal (root): remove the snippet block, `apachectl configtest`,
      reload; `systemctl disable --now` the timer and unit; remove the unit
      files, `/usr/local/libexec/marcedit-next-watchdog`, `daemon-reload`;
      remove the sudoers file, the attestation file, `/etc/marcedit-next.env`,
      `/opt/marcedit-next`, the user.

Out of scope:
- Changing any deploy file or script; production's guide (`docs/its-setup.md`).

Likely files:
- `docs/next-service.md`

Acceptance tests:
- The orchestrator reads it as ITS would against the files in `deploy/next/`
  and `scripts/next/`: every step runs in order, none assumes a later one,
  every path and command matches the files (a doc ticket: no tests).

Verification:
- Runner (`host_gates`): the usual gates (nothing should change).

Plan:
- (S)

Handoff:
- Head e43f051 (build be86dbc + fix round 1). Host gates passed: full 2914 passed/45 skipped, API 94, deploy 55, Apache check, frontend 55. Private handoffs: marcedit-web-coordination/handoffs/TASK-284.md, TASK-284-fr1.md.

Review:
- Code review (Astra, Neon) BLOCKING on be86dbc; fix round 1 fixed 9 items (chained root blocks, fresh-install guard, upload cleanup, data/ traversal check, watchdog stop on removal, SELinux boolean kept, PyPI note, no repeated deploy block). 2 findings declined (crafted sidecar; before/after production measurements belong to TASK-275). Owner OK 2026-12-07; merged.
