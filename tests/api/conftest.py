from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest

from marcedit_web.lib import db


PROXY_SECRET = "synthetic-proxy-secret-" + "s" * 64
ORIGIN = "https://api.example.invalid"


STORAGE_SETTINGS = (
    "MARCEDIT_WEB_DB_PATH",
    "MARCEDIT_WEB_AUDIT_DIR",
    "MARCEDIT_WEB_TASKS_ROOT",
    "MARCEDIT_WEB_UPLOADS_ROOT",
    "MARCEDIT_WEB_JOB_FILES_ROOT",
    "MARCEDIT_WEB_OPERATIONS_ROOT",
    "MARCEDIT_WEB_SNAPSHOTS_ROOT",
)


@pytest.fixture
def configure_dev(monkeypatch, tmp_path):
    def configure(data_root=None, public_url="http://localhost:8080/marcedit-next/"):
        for name in STORAGE_SETTINGS:
            monkeypatch.setenv(name, "")
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv(
            "MARCEDIT_WEB_DATA_ROOT", str(data_root or tmp_path / "data")
        )
        monkeypatch.setenv("MARCEDIT_WEB_PUBLIC_URL", public_url)
        monkeypatch.setenv("MARCEDIT_WEB_DEV_USER", "api-test@example.invalid")
        monkeypatch.setenv("MARCEDIT_WEB_ADMIN_EMAILS", "")
        monkeypatch.setenv("MARCEDIT_WEB_ALLOWED_DOMAINS", "")
        monkeypatch.delenv("MARCEDIT_WEB_PROD", raising=False)
        monkeypatch.delenv("MARCEDIT_WEB_PROXY_SECRET", raising=False)
        monkeypatch.setenv("MARCEDIT_WEB_MODE", "private")
        monkeypatch.delenv("MARCEDIT_WEB_PORT", raising=False)

    return configure


def _configure_proxy(monkeypatch, configure_dev, data_root):
    configure_dev(data_root, public_url=ORIGIN + "/marcedit-next/")
    monkeypatch.setenv("MARCEDIT_WEB_DEV_USER", "0")
    monkeypatch.setenv("MARCEDIT_WEB_PROD", "1")
    monkeypatch.setenv("MARCEDIT_WEB_PROXY_SECRET", PROXY_SECRET)


def _proxy_headers(email):
    return {
        "X-MarcEdit-User": email,
        "X-MarcEdit-Proxy-Attestation": PROXY_SECRET,
        "Origin": ORIGIN,
        "X-MarcEdit-Request": email.lower(),
    }


def _add_user(email, status="approved", role="cataloger"):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO users(email, role, status, created_at) VALUES (?, ?, ?, ?)",
            (email, role, status, "2026-11-24T00:00:00Z"),
        )


def _validate_response(response, schema_name):
    path = (
        Path(__file__).parents[2]
        / "marcedit_web"
        / "schemas"
        / "api"
        / schema_name
    )
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(
        response.get_json()
    )
