# ITS setup: marcedit-next

This guide installs the API service on libtools2 alongside production
`marcedit-web`. Root steps are marked **Root**; deployments are run by
`roconnell` as `marcedit-next`.

## 1. Get the install files

**Root** — clone the public repository at the commit that contains these
install files. The release archive does not contain `deploy/next/`.

```bash
git clone https://github.com/sclibraries/marcedit-web.git /tmp/marcedit-next-setup && \
    git -C /tmp/marcedit-next-setup checkout 25ba687d88daa8519bee75015bc78021299df263 && \
    git -C /tmp/marcedit-next-setup rev-parse HEAD
```

**Check:** the last command prints
`25ba687d88daa8519bee75015bc78021299df263`.

## 2. Create the service account and directories

**Root**

```bash
test ! -e /opt/marcedit-next &&
    useradd --system --user-group --shell /sbin/nologin marcedit-next &&
    install -d -o marcedit-next -g marcedit-next -m 0750 /opt/marcedit-next &&
    install -d -o marcedit-next -g marcedit-next -m 0700 \
        /opt/marcedit-next/data /opt/marcedit-next/backups /opt/marcedit-next/incoming &&
    id -Gn marcedit-next &&
    ls -ld /opt/marcedit-next /opt/marcedit-next/data \
        /opt/marcedit-next/backups /opt/marcedit-next/incoming
```

**Check:** `id -Gn` shows only the private group; `ls -ld` shows requested owners/modes.
Deploy refuses symlinks at `data`, `backups`, `releases`, `.deploy.lock`, or roots overlapping `/var/www/html`; if the root exists, stop and ask (fresh install only).

**Root** — install the example, then edit only the installed copy. Generate
one proxy secret and keep it for step 7; set the admin email in the installed
file too. Do not edit the checked-out example.

```bash
install -o root -g root -m 0600 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next.env.example \
    /etc/marcedit-next.env
openssl rand -hex 32
```

Replace `REPLACE_WITH_GENERATED_SECRET` and
`REPLACE_WITH_ADMIN_EMAIL@example.edu` in `/etc/marcedit-next.env` only.

**Root — check:**

```bash
ls -l /etc/marcedit-next.env
```

The listing shows `root root` and mode `-rw-------`.

## 3. Install the watchdog and configure SELinux

**Root** — install the watchdog executable before checking its SELinux label.

```bash
install -D -o root -g root -m 0755 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next-watchdog.sh \
    /usr/local/libexec/marcedit-next-watchdog &&
    getenforce &&
    restorecon -v /usr/local/libexec/marcedit-next-watchdog &&
    ls -Z /usr/local/libexec/marcedit-next-watchdog &&
    getsebool httpd_can_network_connect
```

If `getsebool` reports `on`, leave the boolean as it is. If it reports `off`,
**Root** runs:

```bash
setsebool -P httpd_can_network_connect on &&
    getsebool httpd_can_network_connect
```

**Check:** `getenforce` reports `Enforcing`; `ls -Z` shows the restored label;
`getsebool` reports `httpd_can_network_connect --> on`. If access is denied,
read recent AVC records:

```bash
ausearch -m avc -ts recent
```

## 4. Install sudoers

**Root** — validate the source fragment, install it without a dot in its
filename, then validate the installed file.

```bash
visudo -cf /tmp/marcedit-next-setup/deploy/next/marcedit-next.sudoers &&
install -o root -g root -m 0440 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next.sudoers \
    /etc/sudoers.d/marcedit-next &&
    visudo -cf /etc/sudoers.d/marcedit-next &&
    ls -l /etc/sudoers.d/marcedit-next
```

The rules allow `marcedit-next` to stop and start `marcedit-next.service` as
root; they allow `roconnell` to run commands as `marcedit-next`.

**Check:** both `visudo` checks succeed; the listing shows `root root` and
mode `-r--r-----`.

## 5. Install and enable the units

**Root** — enable the API unit without starting it; no release exists yet.

```bash
install -o root -g root -m 0644 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next.service \
    /etc/systemd/system/marcedit-next.service
install -o root -g root -m 0644 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next-watchdog.service \
    /etc/systemd/system/marcedit-next-watchdog.service
install -o root -g root -m 0644 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next-watchdog.timer \
    /etc/systemd/system/marcedit-next-watchdog.timer
systemctl daemon-reload
systemctl enable marcedit-next.service
systemctl enable --now marcedit-next-watchdog.timer
systemctl is-enabled marcedit-next.service marcedit-next-watchdog.timer
systemctl is-active marcedit-next-watchdog.timer
```

**Check:** the service is enabled but not started; the watchdog timer is enabled and active.

## 6. Deploy the first release

**Deployer, on the release machine** — the release process creates the archive
and checksum sidecar in `dist-release/`. Use the same 40-character commit SHA
in both filenames. Run these commands from the repository root.

```bash
RELEASE_SHA='<40-character release SHA>'
scp "dist-release/marcedit-next-${RELEASE_SHA}.tar.gz" roconnell@libtools2.smith.edu:/tmp/ &&
    scp "dist-release/marcedit-next-${RELEASE_SHA}.tar.gz.sha256" roconnell@libtools2.smith.edu:/tmp/
```

**Check:** both files are in `/tmp` on libtools2 with their exact names.

**Deployer, on libtools2 as `roconnell`** — copy them into `incoming/`, verify
the sidecar there before extracting the release bundle so its
`scripts/next/deploy.sh` is available.

```bash
RELEASE_SHA='<40-character release SHA>'
chmod 0644 "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz" \
    "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz.sha256" &&
    sudo -u marcedit-next cp "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz" /opt/marcedit-next/incoming/ &&
    sudo -u marcedit-next cp "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz.sha256" /opt/marcedit-next/incoming/ &&
    rm -f "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz" \
        "/tmp/marcedit-next-${RELEASE_SHA}.tar.gz.sha256" &&
    sudo -u marcedit-next bash -c '
    cd /opt/marcedit-next/incoming &&
    sha256sum -c "marcedit-next-${1}.tar.gz.sha256" &&
    tar -xzf "marcedit-next-${1}.tar.gz" -C /opt/marcedit-next/incoming
' _ "$RELEASE_SHA" &&
    sudo -u marcedit-next \
    "/opt/marcedit-next/incoming/marcedit-next-${RELEASE_SHA}/scripts/next/deploy.sh" \
    "/opt/marcedit-next/incoming/marcedit-next-${RELEASE_SHA}.tar.gz" &&
    curl -fsS http://127.0.0.1:8503/marcedit-next/api/v1/health
```

**Check:** the sidecar reports `OK` before extraction; health returns HTTP 200 with `{"ok": true}`.
`deploy.sh` builds the release's `.venv` as `marcedit-next` using `pip install -r requirements-api.txt`; libtools2 needs PyPI access (campus proxy if required).

## 7. Add Apache proxying and sign in

**Root** — after the loopback health check succeeds, install the attestation
example first. Edit only this installed copy and replace
`REPLACE_WITH_SECRET` with the same secret used in `/etc/marcedit-next.env`.

```bash
install -o root -g apache -m 0640 \
    /tmp/marcedit-next-setup/deploy/next/marcedit-next-attestation.conf.example \
    /etc/httpd/marcedit-next-attestation.conf
```

**Root — check:**

```bash
ls -l /etc/httpd/marcedit-next-attestation.conf
```

The listing shows `root apache` and mode `-rw-r-----`.

**Root** — find the existing libtools2 `*:443` vhost with `apachectl -S`.
In that vhost, add the contents of
`/tmp/marcedit-next-setup/deploy/next/marcedit-next.conf.snippet`.

```bash
apachectl -S
```

**Check:** the snippet is inside the existing `*:443` vhost and its
attestation `Include` names `/etc/httpd/marcedit-next-attestation.conf`.

**Root**

```bash
apachectl configtest &&
    systemctl reload httpd &&
    rm -rf /tmp/marcedit-next-setup
```

**Check:** configtest reports `Syntax OK`; reload succeeds. Sign in at
`https://libtools2.smith.edu/marcedit-next/`. Keep the trailing slash; the
bare `/marcedit-next` returns 404 after sign-in.

## 8. Deploy later releases, roll back and inspect logs

**Deployer** — repeat step 6's transfer, copy, checksum and extraction with a
new SHA. An installed SHA cannot be deployed again; roll forward with a new
SHA. Each deployment after the first backs up the previous data. The first
deployment creates no backup.

**Deployer, on libtools2 as `roconnell`** — pass a backup name from
`/opt/marcedit-next/backups/`, not a path.

```bash
sudo -u marcedit-next ls -1 /opt/marcedit-next/backups
BACKUP_NAME='<backup name from the list>'
sudo -u marcedit-next /opt/marcedit-next/current/scripts/next/rollback.sh "$BACKUP_NAME"
```

**Check:** rollback reports completion and the health endpoint answers 200;
there is nothing to roll back to until the second release.

**Root or an account with system journal read access** — the supplied sudoers
fragment does not grant journal access to the deployer.

```bash
journalctl -u marcedit-next
```

## 9. Check production remains inaccessible

**Deployer, on libtools2 as `roconnell`** — run the TASK-275 step 1 access
check outside systemd. This checks the production database, `.env` and
`data/` without reading or writing their contents.

```bash
sudo -u marcedit-next sh -c '
    for path in \
        /var/www/html/marcedit-web/data/marcedit.db \
        /var/www/html/marcedit-web/.env \
        /var/www/html/marcedit-web/data; do
        if test -r "$path" || test -w "$path"; then
            printf "Unexpected read or write access: %s\n" "$path" >&2
            exit 1
        fi
    done &&
    ! test -x /var/www/html/marcedit-web/data
'
```

**Check:** the command succeeds only if production's DB, `.env` and `data/`
are unreadable and unwritable, and `data/` is not traversable.

## 10. Remove the second service

**Root** — remove the snippet block from the existing `*:443` vhost, then
validate and reload Apache before removing the included attestation file.

```bash
apachectl configtest &&
    systemctl reload httpd
```

**Check:** configtest reports `Syntax OK` and Apache reload succeeds.

**Root**

Leave `httpd_can_network_connect` unchanged; production's Apache proxy may use it.

```bash
systemctl disable --now marcedit-next-watchdog.timer \
    marcedit-next-watchdog.service marcedit-next.service &&
rm -f /etc/systemd/system/marcedit-next.service \
    /etc/systemd/system/marcedit-next-watchdog.service \
    /etc/systemd/system/marcedit-next-watchdog.timer \
    /usr/local/libexec/marcedit-next-watchdog &&
systemctl daemon-reload &&
rm -f /etc/sudoers.d/marcedit-next \
    /etc/httpd/marcedit-next-attestation.conf \
    /etc/marcedit-next.env &&
rm -rf /opt/marcedit-next &&
userdel marcedit-next &&
! id marcedit-next
```

**Check:** both units are disabled, the unit files and service paths are
absent, and the last command reports no such user.
