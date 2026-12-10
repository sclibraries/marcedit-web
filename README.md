# Smith Metadata Studio

An independently developed web application for viewing, validating, editing,
and comparing MARC21 metadata. It is deployed at
https://libtools2.smith.edu/marcedit-web/ behind Apache + mod_shib on
RHEL 8.10.

MarcEdit is used only as a referential identifier for supported external
MarcEdit task and mnemonic text formats; it is not the application's identity.
This project is not affiliated with or endorsed by MarcEdit or its author.

See `docs/application-overview.md` for the current architecture and
recommended speed, consistency, and hardening improvements.

See `docs/jobs.md` for how Jobs work as shared cataloging workspaces,
including how to add MARC files to a job.

## Local development

Prerequisite: Python 3.9 (pinned in `pyproject.toml`). On macOS:
`brew install python@3.9`. On Linux: use your distro's Python 3.9
package; on RHEL: `dnf module install python39`.

```sh
git clone <repo URL>
cd marcedit-web

python3.9 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install -e ".[dev]"

streamlit run marcedit_web/App.py
```

The app loads at `http://localhost:8501/`.

For the API/frontend stack, run `bash scripts/next/local-stack.sh up` and stop it with
`bash scripts/next/local-stack.sh down`. Open `https://localhost:8443/marcedit-next/`
and accept its self-signed certificate. Sign in as `admin@example.invalid` or
`cataloger@example.invalid` (password `local-password`). Wipe local data with
`docker compose --env-file /dev/null -f docker-compose.next.yml -p marcedit-next-local down -v`.

**Private Docker UI review always requires Google authentication.** Do not
disable or bypass authentication for local review of Tasks, Jobs, Operations,
or other private workflows. Copy `.streamlit/secrets.toml.example` to
`.streamlit/secrets.toml`, configure its Google OAuth values, and keep the file
untracked. The local OAuth client must allow
`http://localhost:8501/oauth2callback` as its redirect URI. Public-mode and
automated test containers remain separate anonymous surfaces.

## Tasks

Cataloger instructions for the Run, Library, Create, and Import workspace are
in [`docs/task-workspace.md`](docs/task-workspace.md).

Run the test suite:

```sh
pytest
```

## Stack

- Python 3.9 (hard — RedHat ships 3.9)
- Streamlit (multi-page app)
- pymarc
- streamlit-ace (for the Record Editor page)

## Layout

```
marcedit_web/
  App.py               # Streamlit navigation entrypoint
  views/               # thin page scripts registered by App.py
  render/              # Streamlit UI for each workflow
  lib/                 # parsers, validators, transforms, storage helpers
data/
  marc-rules.txt       # single source of truth for validation rules
                       # and click-through tooltip help
tests/
.tickets/              # local ticket log (one .md per feature stage)
```

## Deployment docs

- `docs/deployment.md` — canonical operator reference for the
  native-Python deploy at `libtools2.smith.edu/marcedit-web`:
  environment variables, identity model, service management,
  audit log, and smoke tests.
- `docs/its-setup.md` — one-page brief for ITS covering the four
  one-time root operations needed to onboard a new host.
- `.github/workflows/test.yml` runs `pytest` on Python 3.9 against
  every push and PR; required on `main`.

## Tickets

Every code change traces to a ticket under `.tickets/TASK-NNN-<slug>.md`
(see `CLAUDE.md` Rule 13). Bootstrap stage = `TASK-001-bootstrap.md`.
