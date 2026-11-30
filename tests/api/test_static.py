from pathlib import Path

import pytest

from marcedit_web.api import create_app
from tests.api.conftest import (
    _add_user,
    _configure_proxy,
    _proxy_headers,
)


INDEX = b"<!doctype html><title>synthetic frontend</title>"
ASSET = b"window.syntheticFrontend = true;"
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"


@pytest.fixture
def frontend_app(monkeypatch, tmp_path, configure_dev):
    frontend_dist = tmp_path / "dist"
    (frontend_dist / "assets").mkdir(parents=True)
    (frontend_dist / "index.html").write_bytes(INDEX)
    (frontend_dist / "assets" / "app-abc123.js").write_bytes(ASSET)
    (frontend_dist / "favicon.ico").write_bytes(b"synthetic favicon")
    monkeypatch.setenv("MARCEDIT_WEB_FRONTEND_DIST", str(frontend_dist))
    _configure_proxy(monkeypatch, configure_dev, tmp_path / "data")
    return create_app(), frontend_dist


def _assert_security_headers(response):
    assert response.headers["Content-Security-Policy"] == CSP
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def _assert_json_404(response):
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "http-error"
    assert response.headers["X-MarcEdit-Api"] == "1"
    assert response.headers["Cache-Control"] == "no-store"
    _assert_security_headers(response)


@pytest.mark.parametrize(
    "path,body,cache_control",
    [
        ("/", INDEX, "no-cache"),
        ("/admin", INDEX, "no-cache"),
        ("/apiary", INDEX, "no-cache"),
        ("/static/x", INDEX, "no-cache"),
        (
            "/assets/app-abc123.js",
            ASSET,
            "public, max-age=31536000, immutable",
        ),
        ("/favicon.ico", b"synthetic favicon", "no-cache"),
    ],
)
def test_frontend_files_and_deep_links_need_no_identity(
    path, body, cache_control, frontend_app
):
    app, _ = frontend_app

    response = app.test_client().get(path)

    assert response.status_code == 200
    assert response.data == body
    assert response.headers["Cache-Control"] == cache_control
    assert "X-MarcEdit-Api" not in response.headers
    _assert_security_headers(response)


@pytest.mark.parametrize(
    "path,method,identity,expected_status",
    [
        ("/assets/missing.js", "GET", None, 404),
        ("/api", "GET", None, 404),
        ("/api/other", "GET", None, 404),
        ("/api/v1/unknown", "GET", "cataloger", 404),
        (
            "/api/v1/admin/users/approve",
            "GET",
            "admin",
            405,
        ),
        ("/admin", "POST", None, 404),
    ],
)
def test_missing_or_wrong_method_paths_remain_json_errors(
    path, method, identity, expected_status, frontend_app
):
    app, _ = frontend_app
    headers = {}
    if identity:
        email = identity + "@example.invalid"
        _add_user(email, role=identity)
        headers = _proxy_headers(email)

    response = app.test_client().open(path, method=method, headers=headers)

    if expected_status == 404:
        _assert_json_404(response)
    else:
        assert response.status_code == expected_status
        assert response.get_json()["error"]["code"] == "http-error"
        assert response.headers["X-MarcEdit-Api"] == "1"
        assert response.headers["Cache-Control"] == "no-store"
        _assert_security_headers(response)


def test_head_deep_link_has_page_headers_and_no_body(frontend_app):
    app, _ = frontend_app

    response = app.test_client().head("/")

    assert response.status_code == 200
    assert response.data == b""
    assert response.headers["Cache-Control"] == "no-cache"
    assert "X-MarcEdit-Api" not in response.headers
    _assert_security_headers(response)


@pytest.mark.parametrize("path_kind", ["parent", "encoded-parent", "encoded-slash", "absolute"])
def test_paths_cannot_serve_files_next_to_the_build(path_kind, frontend_app):
    app, frontend_dist = frontend_app
    adjacent_file = frontend_dist.parent / "outside.txt"
    adjacent_file.write_bytes(b"synthetic adjacent file")
    paths = {
        "parent": "/../outside.txt",
        "encoded-parent": "/%2e%2e/outside.txt",
        "encoded-slash": "/..%2foutside.txt",
        "absolute": str(adjacent_file),
    }

    response = app.test_client().get(paths[path_kind])

    assert b"synthetic adjacent file" not in response.data
    _assert_security_headers(response)


@pytest.mark.parametrize("build_state", ["missing-folder", "missing-index"])
def test_api_starts_without_a_complete_frontend_build(
    build_state, monkeypatch, tmp_path, configure_dev
):
    frontend_dist = tmp_path / "dist"
    if build_state == "missing-index":
        (frontend_dist / "assets").mkdir(parents=True)
        (frontend_dist / "assets" / "app-abc123.js").write_bytes(ASSET)
    monkeypatch.setenv("MARCEDIT_WEB_FRONTEND_DIST", str(frontend_dist))
    _configure_proxy(monkeypatch, configure_dev, tmp_path / "data")
    app = create_app()
    email = "approved@example.invalid"
    _add_user(email)

    health = app.test_client().get("/api/v1/health", headers=_proxy_headers(email))
    assert health.status_code == 200
    assert health.get_json() == {"ok": True}
    assert health.headers["X-MarcEdit-Api"] == "1"
    assert health.headers["Cache-Control"] == "no-store"
    _assert_security_headers(health)
    _assert_json_404(app.test_client().get("/"))
    _assert_json_404(app.test_client().get("/assets/app-abc123.js"))
