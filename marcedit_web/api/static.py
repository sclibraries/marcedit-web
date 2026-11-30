"""Serve the built frontend for non-API paths."""

from pathlib import Path

from flask import g, request, send_from_directory
from werkzeug.exceptions import NotFound
from werkzeug.utils import safe_join


def register_not_found_handler(app, frontend_dist: Path, http_error_handler) -> None:
    @app.errorhandler(NotFound)
    def serve_frontend(error):
        if (
            request.method not in ("GET", "HEAD")
            or request.path == "/api"
            or request.path.startswith("/api/")
            or not frontend_dist.is_dir()
            or not (frontend_dist / "index.html").is_file()
        ):
            return http_error_handler(error)

        relative_path = request.path.lstrip("/")
        file_path = safe_join(str(frontend_dist), relative_path)
        if file_path and Path(file_path).is_file():
            response = send_from_directory(frontend_dist, relative_path)
        elif request.path.startswith("/assets/"):
            return http_error_handler(error)
        else:
            response = send_from_directory(frontend_dist, "index.html")

        g.frontend_file_served = True
        return response
