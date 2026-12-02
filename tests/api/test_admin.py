from __future__ import annotations

import json

import pytest

from marcedit_web.api import create_app
from marcedit_web.lib import authz, db
from tests.api.conftest import (
    _add_user,
    _configure_proxy,
    _proxy_headers,
    _validate_response,
)


_ACTOR = "admin@example.invalid"


def _configure_admin(monkeypatch, configure_dev, data_root):
    _configure_proxy(monkeypatch, configure_dev, data_root)
    monkeypatch.setenv("MARCEDIT_WEB_ADMIN_EMAILS", _ACTOR)


def _post(client, path, body, email=_ACTOR):
    return client.post(path, json=body, headers=_proxy_headers(email))


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/admin/access"),
        ("POST", "/api/v1/admin/users/approve"),
        ("POST", "/api/v1/admin/users/revoke"),
        ("POST", "/api/v1/admin/users/role"),
        ("POST", "/api/v1/admin/domains/add"),
        ("POST", "/api/v1/admin/domains/remove"),
    ],
)
def test_cataloger_is_refused_on_every_admin_route(
    method, path, monkeypatch, tmp_path, configure_dev
):
    _configure_proxy(monkeypatch, configure_dev, tmp_path / "data")
    monkeypatch.setenv("MARCEDIT_WEB_ALLOWED_DOMAINS", "example.invalid")
    app = create_app()
    client = app.test_client()
    headers = _proxy_headers("cataloger@example.invalid")
    if method == "GET":
        response = client.get(path, headers=headers)
    else:
        response = client.post(
            path,
            data='{"broken":',
            content_type="application/json",
            headers=headers,
        )

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "admin-only"
    _validate_response(response, "error.schema.json")
    assert authz.get_user("cataloger@example.invalid")["status"] == "approved"
    assert authz.get_user("not-created@example.invalid") is None
    with db.connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE kind='auth.admin-only'"
        ).fetchone()[0] == 1


def test_admin_changes_are_idempotent_audited_and_apply_to_next_request(
    monkeypatch, tmp_path, configure_dev
):
    _configure_admin(monkeypatch, configure_dev, tmp_path / "data")
    app = create_app()
    client = app.test_client()
    target = "target@example.invalid"
    _add_user(target, status="pending", role="admin")

    access = client.get("/api/v1/admin/access", headers=_proxy_headers(_ACTOR))
    assert access.status_code == 200
    _validate_response(access, "admin-access.schema.json")

    first_approval = _post(
        client, "/api/v1/admin/users/approve", {"email": target}
    )
    assert first_approval.status_code == 200
    _validate_response(first_approval, "admin-access.schema.json")
    approved = authz.get_user(target)
    assert approved["status"] == "approved"
    assert approved["role"] == "admin"
    assert approved["approved_by"] == _ACTOR
    assert client.get(
        "/api/v1/admin/access", headers=_proxy_headers(target)
    ).status_code == 200
    with db.connect() as conn:
        conn.execute(
            "UPDATE users SET approved_at=?, approved_by=? WHERE email=?",
            ("2026-11-23T23:59:59Z", "previous@example.invalid", target),
        )
    existing_approval = _post(
        client, "/api/v1/admin/users/approve", {"email": target}
    )
    assert existing_approval.status_code == 200
    _validate_response(existing_approval, "admin-access.schema.json")
    unchanged = authz.get_user(target)
    assert unchanged["role"] == "admin"
    assert unchanged["approved_at"] == "2026-11-23T23:59:59Z"
    assert unchanged["approved_by"] == "previous@example.invalid"

    role_responses = [
        _post(
            client,
            "/api/v1/admin/users/role",
            {"email": target, "role": "cataloger"},
        )
        for _ in range(2)
    ]
    for response in role_responses:
        assert response.status_code == 200
        _validate_response(response, "admin-access.schema.json")
    role_denied = client.get(
        "/api/v1/admin/access", headers=_proxy_headers(target)
    )
    assert role_denied.status_code == 403
    assert role_denied.get_json()["error"]["code"] == "admin-only"

    revoke_responses = [
        _post(client, "/api/v1/admin/users/revoke", {"email": target})
        for _ in range(2)
    ]
    for response in revoke_responses:
        assert response.status_code == 200
        _validate_response(response, "admin-access.schema.json")
    next_request = client.get("/api/v1/me", headers=_proxy_headers(target))
    assert next_request.status_code == 200
    assert next_request.get_json()["outcome"] == "revoked"

    for _ in range(2):
        response = _post(
            client, "/api/v1/admin/domains/add", {"domain": "team.invalid"}
        )
        assert response.status_code == 200
        _validate_response(response, "admin-access.schema.json")
    _add_user("existing@team.invalid")
    for _ in range(2):
        response = _post(
            client, "/api/v1/admin/domains/remove", {"domain": "TEAM.INVALID"}
        )
        assert response.status_code == 200
        _validate_response(response, "admin-access.schema.json")
    assert authz.authorize("existing@team.invalid").outcome == "approved"
    assert authz.authorize("new@team.invalid").outcome == "pending"

    with db.connect() as conn:
        rows = conn.execute(
            "SELECT user_email, kind, payload_json FROM audit_events"
            " WHERE kind IN ('auth.approved', 'auth.role_changed',"
            " 'auth.revoked', 'auth.domain_added', 'auth.domain_removed')"
            " ORDER BY id"
        ).fetchall()
    events = [
        (row["user_email"], row["kind"], json.loads(row["payload_json"]))
        for row in rows
    ]
    assert [(user, kind) for user, kind, _payload in events] == [
        (target, "auth.approved"),
        (target, "auth.role_changed"),
        (target, "auth.revoked"),
        (_ACTOR, "auth.domain_added"),
        (_ACTOR, "auth.domain_removed"),
    ]
    assert all(payload["actor"] == _ACTOR for _user, _kind, payload in events)
    assert events[-2][2]["domain"] == "team.invalid"
    assert events[-1][2]["domain"] == "team.invalid"


@pytest.mark.parametrize(
    "path,body,expected_status,expected_code,expected_message",
    [
        (
            "/api/v1/admin/users/approve",
            {"email": "not-an-email"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/domains/add",
            {"domain": "bad..invalid"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/approve",
            {},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/revoke",
            {"email": "person@example.invalid", "extra": "field"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/role",
            {"email": "person@example.invalid", "role": "admin", "extra": "field"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/domains/add",
            {"domain": "team.invalid", "extra": "field"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/approve",
            {"email": 17},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/domains/remove",
            [],
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/approve",
            {"email": "person@example.invalid\n"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/approve",
            {"email": "\ud800"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/role",
            {"email": "person@example.invalid", "role": "owner"},
            400,
            "invalid-request",
            "Check the email, domain or role and try again.",
        ),
        (
            "/api/v1/admin/users/approve",
            {"email": "missing@example.invalid"},
            404,
            "not-found",
            "No one with that email has signed in yet.",
        ),
        (
            "/api/v1/admin/users/revoke",
            {"email": "missing@example.invalid"},
            404,
            "not-found",
            "No one with that email has signed in yet.",
        ),
        (
            "/api/v1/admin/users/role",
            {"email": "missing@example.invalid", "role": "admin"},
            404,
            "not-found",
            "No one with that email has signed in yet.",
        ),
    ],
    ids=[
        "malformed-email",
        "malformed-domain",
        "missing-field",
        "extra-field",
        "extra-role-field",
        "extra-domain-field",
        "non-text-field",
        "non-object-body",
        "line-break",
        "lone-surrogate",
        "unknown-role",
        "unknown-approve-email",
        "unknown-revoke-email",
        "unknown-role-email",
    ],
)
def test_admin_rejects_invalid_bodies_without_writing(
    path,
    body,
    expected_status,
    expected_code,
    expected_message,
    monkeypatch,
    tmp_path,
    configure_dev,
):
    _configure_admin(monkeypatch, configure_dev, tmp_path / "data")
    app = create_app()
    client = app.test_client()
    before_users = authz.list_users()
    before_domains = authz.list_domains()
    with db.connect() as conn:
        before_audits = conn.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

    response = _post(client, path, body)

    assert response.status_code == expected_status
    _validate_response(response, "error.schema.json")
    assert response.get_json()["error"] == {
        "code": expected_code,
        "message": expected_message,
    }
    assert authz.get_user("missing@example.invalid") is None
    assert authz.list_users() == before_users
    assert authz.list_domains() == before_domains
    with db.connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0] == before_audits


def test_admin_body_over_64_kb_is_refused_without_writing(
    monkeypatch, tmp_path, configure_dev
):
    _configure_admin(monkeypatch, configure_dev, tmp_path / "data")
    client = create_app().test_client()
    body = '{"domain":"' + ("a" * (64 * 1024)) + '"}'

    response = client.post(
        "/api/v1/admin/domains/add",
        data=body,
        content_type="application/json",
        headers=_proxy_headers(_ACTOR),
    )

    assert response.status_code == 413
    _validate_response(response, "error.schema.json")
    assert authz.list_domains() == []
    with db.connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE kind='auth.domain_added'"
        ).fetchone()[0] == 0


def test_settings_are_reported_and_protected_from_admin_mutations(
    monkeypatch, tmp_path, configure_dev
):
    _configure_admin(monkeypatch, configure_dev, tmp_path / "data")
    settings_admin = "settings@example.invalid"
    monkeypatch.setenv(
        "MARCEDIT_WEB_ADMIN_EMAILS", "{},{}".format(_ACTOR, settings_admin)
    )
    monkeypatch.setenv("MARCEDIT_WEB_ALLOWED_DOMAINS", "seed.invalid")
    app = create_app()
    client = app.test_client()
    _add_user(
        "old-bootstrap@example.invalid",
        status="approved",
        role="cataloger",
    )
    with db.connect() as conn:
        conn.execute(
            "UPDATE users SET approved_by='__bootstrap__'"
            " WHERE email='old-bootstrap@example.invalid'"
        )
        conn.execute(
            "INSERT INTO allowed_domains(domain, added_at, added_by)"
            " VALUES ('old.invalid', '2026-11-24T00:00:00Z', '__bootstrap__')"
        )

    response = client.get("/api/v1/admin/access", headers=_proxy_headers(_ACTOR))
    assert response.status_code == 200
    _validate_response(response, "admin-access.schema.json")
    body = response.get_json()
    users = {user["email"]: user for user in body["users"]}
    domains = {domain["domain"]: domain for domain in body["domains"]}
    assert users[_ACTOR]["from_settings"] is True
    assert users[settings_admin]["from_settings"] is True
    assert users["old-bootstrap@example.invalid"]["from_settings"] is False
    assert domains["seed.invalid"]["from_settings"] is True
    assert domains["old.invalid"]["from_settings"] is False

    approved_before = authz.get_user(settings_admin)
    with db.connect() as conn:
        before_noop_audits = conn.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
    assert _post(
        client,
        "/api/v1/admin/users/approve",
        {"email": settings_admin},
    ).status_code == 200
    assert _post(
        client,
        "/api/v1/admin/users/role",
        {"email": settings_admin, "role": "admin"},
    ).status_code == 200
    assert authz.get_user(settings_admin) == approved_before
    with db.connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0] == before_noop_audits

    for path, body in [
        ("/api/v1/admin/users/revoke", {"email": settings_admin}),
        (
            "/api/v1/admin/users/role",
            {"email": settings_admin, "role": "cataloger"},
        ),
        ("/api/v1/admin/domains/remove", {"domain": "seed.invalid"}),
    ]:
        refused = _post(client, path, body)
        assert refused.status_code == 409
        assert refused.get_json()["error"]["code"] == "from-settings"
        _validate_response(refused, "error.schema.json")
