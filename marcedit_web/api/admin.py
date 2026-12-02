"""Admin access API handlers."""

from __future__ import annotations

import json
from pathlib import Path

from flask import g, jsonify, request
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from marcedit_web.lib import authz, db


_SCHEMA_DIR = Path(__file__).parents[1] / "schemas" / "api"
_BODY_SCHEMAS = {
    name: Draft202012Validator(
        json.loads((_SCHEMA_DIR / filename).read_text(encoding="utf-8")),
        format_checker=FormatChecker(),
    )
    for name, filename in (
        ("user", "admin-user-request.schema.json"),
        ("role", "admin-role-request.schema.json"),
        ("domain", "admin-domain-request.schema.json"),
    )
}


class AdminError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _body(schema_name: str) -> dict:
    request.max_content_length = 64 * 1024
    body = request.get_json(silent=True)
    if isinstance(body, dict):
        body = dict(body)
        for field in ("email", "domain"):
            if isinstance(body.get(field), str):
                body[field] = body[field].strip(" ").lower()
    try:
        _BODY_SCHEMAS[schema_name].validate(body)
    except ValidationError:
        raise AdminError(
            "invalid-request",
            "Check the email, domain or role and try again.",
            400,
        )
    return body


def _settings_admins() -> set[str]:
    return set(db._split_env_csv("MARCEDIT_WEB_ADMIN_EMAILS"))


def _settings_domains() -> set[str]:
    return set(db._split_env_csv("MARCEDIT_WEB_ALLOWED_DOMAINS"))


def get_access():
    settings_admins = _settings_admins()
    settings_domains = _settings_domains()
    users = authz.list_users()
    for user in users:
        user["from_settings"] = user["email"] in settings_admins
    domains = [
        {"domain": domain, "from_settings": domain in settings_domains}
        for domain in authz.list_domains()
    ]
    return jsonify({"users": users, "domains": domains})


def approve_user():
    body = _body("user")
    if authz.get_user(body["email"]) is None:
        raise AdminError(
            "not-found",
            "No one with that email has signed in yet.",
            404,
        )
    authz.approve_existing_user(body["email"], by=g.api_access.email)
    return get_access()


def revoke_user():
    body = _body("user")
    if authz.get_user(body["email"]) is None:
        raise AdminError(
            "not-found",
            "No one with that email has signed in yet.",
            404,
        )
    if body["email"] in _settings_admins():
        raise AdminError(
            "from-settings",
            "This administrator is managed by service settings.",
            409,
        )
    authz.revoke_user(body["email"], by=g.api_access.email)
    return get_access()


def set_user_role():
    body = _body("role")
    if authz.get_user(body["email"]) is None:
        raise AdminError(
            "not-found",
            "No one with that email has signed in yet.",
            404,
        )
    if body["email"] in _settings_admins() and body["role"] == "cataloger":
        raise AdminError(
            "from-settings",
            "This administrator is managed by service settings.",
            409,
        )
    authz.set_role(body["email"], body["role"], by=g.api_access.email)
    return get_access()


def add_domain():
    body = _body("domain")
    authz.add_domain(body["domain"], by=g.api_access.email)
    return get_access()


def remove_domain():
    body = _body("domain")
    if body["domain"] in _settings_domains():
        raise AdminError(
            "from-settings",
            "This domain is managed by service settings.",
            409,
        )
    authz.remove_domain(body["domain"], by=g.api_access.email)
    return get_access()
