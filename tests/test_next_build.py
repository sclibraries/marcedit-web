"""Acceptance tests for the second service release builder."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest


SCRIPT = Path("scripts/next/build-release.sh")


def _repo_root() -> Path:
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").exists():
        pytest.skip("tests/test_next_build.py requires a Git checkout")
    return root


def _clone_repo(root: Path, destination: Path) -> None:
    subprocess.run(
        ["git", "clone", "--quiet", str(root), str(destination)],
        check=True,
        capture_output=True,
        text=True,
    )


def test_clean_clone_builds_checked_release_archive(tmp_path: Path) -> None:
    """A reviewed commit produces a complete, checksummed deployable archive."""
    if shutil.which("docker") is None:
        pytest.skip("Docker is not on PATH")

    root = _repo_root()
    clone = tmp_path / "clone"
    _clone_repo(root, clone)
    subprocess.run([str(clone / SCRIPT)], cwd=clone, check=True, capture_output=True, text=True)

    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=clone,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    release_name = f"marcedit-next-{sha}"
    archive_path = clone / "dist-release" / f"{release_name}.tar.gz"
    checksum_path = clone / "dist-release" / f"{release_name}.tar.gz.sha256"
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    assert checksum_path.read_text() == f"{digest}  {archive_path.name}\n"

    with tarfile.open(archive_path, "r:gz") as archive:
        members = {member.name.rstrip("/") for member in archive.getmembers()}
        required = {
            f"{release_name}/marcedit_web/__init__.py",
            f"{release_name}/marcedit_web/api/__init__.py",
            f"{release_name}/requirements-api.txt",
            f"{release_name}/scripts/next/build-release.sh",
            f"{release_name}/frontend/dist/index.html",
        }
        assert required <= members
        assert any(
            name.startswith(f"{release_name}/marcedit_web/schemas/api/")
            for name in members
        )
        assert all(name == release_name or name.startswith(f"{release_name}/") for name in members)

        forbidden_names = {".streamlit", ".tickets", "data", "tests", "node_modules"}
        allowed_paths = {
            "",
            "frontend",
            "frontend/dist",
            "marcedit_web",
            "marcedit_web/__init__.py",
            "marcedit_web/api",
            "marcedit_web/lib",
            "marcedit_web/schemas",
            "requirements-api.txt",
            "scripts",
            "scripts/next",
        }
        for name in members:
            relative = name[len(release_name) :].lstrip("/")
            assert (
                relative in allowed_paths
                or relative.startswith(
                    (
                        "frontend/dist/",
                        "marcedit_web/api/",
                        "marcedit_web/lib/",
                        "marcedit_web/schemas/",
                        "scripts/next/",
                    )
                )
            )
            parts = Path(name).parts
            assert not any(part.startswith(".env") for part in parts)
            assert not forbidden_names.intersection(parts)
            assert not any(part.endswith((".pem", ".key")) for part in parts)
        assert f"{release_name}/marcedit_web/App.py" not in members

        index_html = archive.extractfile(f"{release_name}/frontend/dist/index.html")
        assert index_html is not None
        html = index_html.read().decode("utf-8")
        asset_paths = re.findall(
            r'''(?:src|href)=["'](/marcedit-next/assets/[^"']+)["']''', html
        )
        assert asset_paths
        for asset_path in asset_paths:
            relative_asset = asset_path.removeprefix("/marcedit-next/")
            assert f"{release_name}/frontend/dist/{relative_asset}" in members


@pytest.mark.parametrize("dirty_file,untracked", [("requirements-api.txt", False), ("untracked.txt", True)])
def test_dirty_clone_refuses_before_running_docker(
    tmp_path: Path, dirty_file: str, untracked: bool
) -> None:
    """Only committed source may become a release, and refusal precedes Docker."""
    root = _repo_root()
    clone = tmp_path / "clone"
    _clone_repo(root, clone)

    changed_path = clone / dirty_file
    if untracked:
        subprocess.run(
            ["git", "-C", str(clone), "config", "status.showUntrackedFiles", "no"],
            check=True,
        )
        changed_path.write_text("unreviewed input\n")
    else:
        changed_path.write_text(changed_path.read_text() + "\n# local change\n")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker_calls = tmp_path / "docker-calls"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/bin/sh\nprintf 'called\\n' >> \"$DOCKER_CALLS\"\nexit 99\n"
    )
    fake_docker.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"
    env["DOCKER_CALLS"] = str(docker_calls)

    result = subprocess.run(
        [str(clone / SCRIPT)],
        cwd=clone,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert dirty_file in result.stderr
    assert "dirty working tree" in result.stderr
    assert not docker_calls.exists()
