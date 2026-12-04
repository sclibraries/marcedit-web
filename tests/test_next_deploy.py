"""Acceptance tests for second-service host checks and release install."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest


if sys.platform != "linux":
    pytest.skip("second-service deploy tests require Linux", allow_module_level=True)
if shutil.which("flock") is None:
    raise RuntimeError("second-service deploy tests require flock on Linux")

import fcntl


REPO_ROOT = Path(__file__).resolve().parents[1]
DEPLOY_SCRIPT = REPO_ROOT / "scripts/next/deploy.sh"
ROLLBACK_SCRIPT = REPO_ROOT / "scripts/next/rollback.sh"
COMMON_SCRIPT = REPO_ROOT / "scripts/next/common.sh"
RELEASE_SHA = "a" * 40
PREVIOUS_SHA = "b" * 40


def _release_archive(
    directory: Path, requirements: str = "", release_sha: str = RELEASE_SHA
) -> Path:
    release_name = f"marcedit-next-{release_sha}"
    archive_path = directory / f"{release_name}.tar.gz"
    files = {
        f"{release_name}/requirements-api.txt": requirements.encode(),
        f"{release_name}/frontend/dist/index.html": b"release frontend\n",
        f"{release_name}/marcedit_web/api/__init__.py": b"",
    }
    with tarfile.open(archive_path, "w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    archive_path.with_name(archive_path.name + ".sha256").write_text(
        f"{digest}  {archive_path.name}\n"
    )
    return archive_path


def _service_root(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "data").mkdir(exist_ok=True)
    (path / "backups").mkdir(exist_ok=True)
    (path / "releases").mkdir(exist_ok=True)
    (path / ".deploy.lock").write_bytes(b"")


def _environment(tmp_path: Path, root: Path, user: str = "marcedit-next") -> tuple[dict, Path]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    sudo_calls = tmp_path / "sudo-calls"
    sudo_rejected = tmp_path / "sudo-rejected"
    started_releases = tmp_path / "started-releases"
    start_markers = tmp_path / "start-markers"
    health_plans = tmp_path / "health-plans"
    curl_calls = tmp_path / "curl-calls"
    health_plans.mkdir(exist_ok=True)
    curl_calls.mkdir(exist_ok=True)
    commands = {
        "id": (
            "#!/bin/sh\n"
            "if [ \"$1\" = \"-un\" ]; then printf '%s\\n' \"$FAKE_EFFECTIVE_USER\"; "
            "else exit 2; fi\n"
        ),
        "sudo": (
            "#!/bin/sh\n"
            "printf '%s\\n' \"$*\" >> \"$SUDO_CALLS\"\n"
            "case \"${3:-}\" in stop|start) ;; *)\n"
            "    printf '%s\\n' \"$*\" >> \"$SUDO_REJECTED\"; exit 2 ;;\n"
            "esac\n"
            "if [ \"$#\" -ne 4 ] || [ \"$1\" != \"-n\" ] "
            "|| [ \"$2\" != \"/bin/systemctl\" ] "
            "|| [ \"$4\" != \"marcedit-next.service\" ]; then\n"
            "    printf '%s\\n' \"$*\" >> \"$SUDO_REJECTED\"; exit 2\n"
            "fi\n"
            "action=$3\n"
            "if [ \"$action\" = \"stop\" ]; then\n"
            "    if [ \"${SUDO_PAUSE_STOP:-}\" = \"1\" ]; then\n"
            "        : > \"$SUDO_STOP_PAUSED\"\n"
            "        attempt=0\n"
            "        while [ ! -f \"$SUDO_STOP_RELEASE\" ]; do\n"
            "            attempt=$((attempt + 1))\n"
            "            if [ \"$attempt\" -ge 1000 ]; then exit 4; fi\n"
            "            /bin/sleep 0.01\n"
            "        done\n"
            "    fi\n"
            "    if [ \"${SERVICE_FAIL_STOP:-}\" = \"1\" ]; then exit 1; fi\n"
            "elif [ \"$action\" = \"start\" ]; then\n"
            "    target=$(readlink -- \"$CURRENT_LINK\") || exit 3\n"
            "    printf '%s\\n' \"$target\" >> \"$STARTED_RELEASES\"\n"
            "    if [ -f \"$DATA_DIR/start-marker\" ]; then\n"
            "        cat \"$DATA_DIR/start-marker\" >> \"$START_MARKERS\"\n"
            "    else printf 'missing\\n' >> \"$START_MARKERS\"; fi\n"
            "    sha=${target##*/}\n"
            "    if [ \"$sha\" = \"$B_RELEASE_SHA\" ]; then\n"
            "        printf 'written\\n' > \"$B_DATA_WRITES\"\n"
            "        printf 'B row\\n' > \"$DATA_DIR/b-row\"\n"
            "        printf 'B extra\\n' > \"$DATA_DIR/b-extra\"\n"
            "        printf 'B marker\\n' > \"$DATA_DIR/start-marker\"\n"
            "    fi\n"
            "    if [ \"$sha\" = \"${SERVICE_FAIL_START_RELEASE:-}\" ]; then exit 1; fi\n"
            "    printf '%s\\n' \"$target\" > \"$LAST_STARTED\"\n"
            "else exit 2; fi\n"
        ),
        "curl": (
            "#!/bin/sh\n"
            "printf '%s\\n' \"$*\" >> \"$CURL_ARG_CALLS\"\n"
            "if [ \"$#\" -ne 9 ] || [ \"$1\" != \"-q\" ] "
            "|| [ \"$2\" != \"-sS\" ] || [ \"$3\" != \"-o\" ] "
            "|| [ \"$4\" != \"/dev/null\" ] || [ \"$5\" != \"-w\" ] "
            "|| [ \"$6\" != \"%{http_code}\" ] || [ \"$7\" != \"--max-time\" ] "
            "|| [ \"$8\" != \"5\" ] "
            "|| [ \"$9\" != \"http://127.0.0.1:8503/marcedit-next/api/v1/health\" ]; then\n"
            "    printf 'bad curl call\\n' >> \"$CURL_BAD_CALLS\"; exit 2\n"
            "fi\n"
            "target=$(cat \"$LAST_STARTED\") || exit 3\n"
            "sha=${target##*/}\n"
            "plan_file=\"$HEALTH_PLAN_DIR/$sha\"\n"
            "count_file=\"$CURL_CALLS_DIR/$sha\"\n"
            "count=0; if [ -f \"$count_file\" ]; then count=$(cat \"$count_file\"); fi\n"
            "count=$((count + 1)); printf '%s\\n' \"$count\" > \"$count_file\"\n"
            "plan=ok; if [ -f \"$plan_file\" ]; then plan=$(cat \"$plan_file\"); fi\n"
            "case \"$plan\" in\n"
            "    never) exit 28 ;;\n"
            "    '503 then ok') if [ \"$count\" -eq 1 ]; then printf '503'; exit 0; fi ;;\n"
            "    ok) ;;\n"
            "    *) exit 2 ;;\n"
            "esac\n"
            "printf '200'\n"
            "exit 0\n"
        ),
        "sleep": "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$SLEEP_CALLS\"\n",
    }
    for name, body in commands.items():
        command = fake_bin / name
        command.write_text(body)
        command.chmod(0o755)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{fake_bin}{os.pathsep}{env.get('PATH', '')}",
            "FAKE_EFFECTIVE_USER": user,
            "SUDO_CALLS": str(sudo_calls),
            "SUDO_REJECTED": str(sudo_rejected),
            "SUDO_STOP_PAUSED": str(tmp_path / "sudo-stop-paused"),
            "SUDO_STOP_RELEASE": str(tmp_path / "sudo-stop-release"),
            "SUDO_PAUSE_STOP": "",
            "STARTED_RELEASES": str(started_releases),
            "START_MARKERS": str(start_markers),
            "CURRENT_LINK": str(root / "current"),
            "DATA_DIR": str(root / "data"),
            "LAST_STARTED": str(tmp_path / "last-started"),
            "B_DATA_WRITES": str(tmp_path / "b-data-writes"),
            "B_RELEASE_SHA": RELEASE_SHA,
            "SERVICE_FAIL_START_RELEASE": "",
            "SERVICE_FAIL_STOP": "",
            "HEALTH_PLAN_DIR": str(health_plans),
            "CURL_CALLS_DIR": str(curl_calls),
            "CURL_BAD_CALLS": str(tmp_path / "curl-bad-calls"),
            "CURL_ARG_CALLS": str(tmp_path / "curl-arg-calls"),
            "SLEEP_CALLS": str(tmp_path / "sleep-calls"),
            "MARCEDIT_NEXT_ROOT": str(root),
            "PIP_NO_INDEX": "1",
            "PIP_CACHE_DIR": str(tmp_path / "pip-cache"),
        }
    )
    return env, sudo_calls


def _prepare_previous_release(root: Path) -> None:
    (root / "releases" / PREVIOUS_SHA).mkdir()
    (root / "releases" / PREVIOUS_SHA / "marker").write_text("release A\n")
    (root / "current").symlink_to(f"releases/{PREVIOUS_SHA}")
    (root / "data" / "a-row").write_text("release A data\n")
    (root / "data" / "a-only").write_text("keep this data\n")
    (root / "data" / "start-marker").write_text("A marker\n")


def _set_health_plan(env: dict, release_sha: str, plan: str) -> None:
    Path(env["HEALTH_PLAN_DIR"], release_sha).write_text(plan)


def _curl_call_count(env: dict, release_sha: str) -> int:
    path = Path(env["CURL_CALLS_DIR"], release_sha)
    return int(path.read_text()) if path.exists() else 0


def _assert_sudo_calls(env: dict, expected=None) -> None:
    calls_path = Path(env["SUDO_CALLS"])
    if expected is None:
        assert not calls_path.exists()
        expected = []
    else:
        call_lines = []
        for action in expected:
            if action == "stop":
                call_lines.append("-n /bin/systemctl stop marcedit-next.service")
            else:
                assert action.startswith("start ")
                call_lines.append("-n /bin/systemctl start marcedit-next.service")
        assert calls_path.read_text().splitlines() == call_lines
    started = [item.split(" ", 1)[1] for item in expected if item.startswith("start ")]
    started_path = Path(env["STARTED_RELEASES"])
    if started:
        assert started_path.read_text().splitlines() == started
    else:
        assert not started_path.exists()
    assert not Path(env["SUDO_REJECTED"]).exists()


def _fail_current_switch(fake_bin: Path) -> None:
    command = fake_bin / "mv"
    command.write_text(
        "#!/bin/sh\n"
        "previous=\nlast=\n"
        "for argument do previous=$last; last=$argument; done\n"
        "if [ \"$last\" = \"$CURRENT_LINK\" ]; then\n"
        "    case \"$previous\" in */current.new-*) exit 1 ;; esac\n"
        "fi\n"
        "exec /bin/mv \"$@\"\n"
    )
    command.chmod(0o755)


def _fail_restore_data_move(fake_bin: Path) -> None:
    command = fake_bin / "mv"
    command.write_text(
        "#!/bin/sh\n"
        "previous=\nlast=\n"
        "for argument do previous=$last; last=$argument; done\n"
        "if [ \"$previous\" = \"$DATA_DIR\" ]; then\n"
        "    case \"$last\" in */data.before-*) exit 1 ;; esac\n"
        "fi\n"
        "exec /bin/mv \"$@\"\n"
    )
    command.chmod(0o755)


def _run_deploy(
    archive_path: Path, env: dict, timeout: int = 60
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(DEPLOY_SCRIPT), str(archive_path)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _run_rollback(
    backup_name: str, env: dict, timeout: int = 60
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(ROLLBACK_SCRIPT), backup_name],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _run_check_host(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", 'source "$1"; check_host', "check-host", str(COMMON_SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


def _snapshot(root: Path) -> dict:
    result = {}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISLNK(info.st_mode):
            state = ("symlink", mode, os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):
            state = ("directory", mode)
        elif stat.S_ISREG(info.st_mode):
            state = ("file", mode, path.read_bytes())
        else:
            state = ("other", mode)
        result[str(path.relative_to(root))] = state
    return result


@pytest.mark.parametrize(
    "case",
    [
        "root_user",
        "marcedit_user",
        "other_user",
        "root_equal_to_protected",
        "root_inside_protected",
        "root_contains_protected",
        "root_symlink_to_protected",
        "production_subpath_with_extra_protection",
        "data_symlink",
        "lock_symlink",
        "current_dangling",
        "current_outside_releases",
        "current_missing_parent_traversal",
        "current_temporary_release",
        "checksum_names_other_file",
        "checksum_digest_wrong",
        "sha_already_installed",
        "uppercase_sha_archive",
        "lock_held",
    ],
)
def test_refusals_leave_the_tree_unchanged_and_never_use_sudo(
    tmp_path: Path, case: str
) -> None:
    """Refusals must happen before production state changes or privileged commands."""
    root = tmp_path / "service"
    protected = tmp_path / "protected"
    protected.mkdir()
    user = "marcedit-next"
    run_host_check = False
    archive_path = _release_archive(tmp_path)
    _service_root(root)

    if case == "root_user":
        user = "root"
    elif case == "marcedit_user":
        user = "marcedit"
    elif case == "other_user":
        user = "someone-else"
    elif case == "root_equal_to_protected":
        root = protected
        _service_root(root)
        run_host_check = True
    elif case == "root_inside_protected":
        root = protected / "nested"
        _service_root(root)
        run_host_check = True
    elif case == "root_contains_protected":
        root = tmp_path / "container"
        protected = root / "protected"
        _service_root(root)
        protected.mkdir()
        run_host_check = True
    elif case == "root_symlink_to_protected":
        root = tmp_path / "service-link"
        root.symlink_to(protected, target_is_directory=True)
        _service_root(root)
        run_host_check = True
    elif case == "production_subpath_with_extra_protection":
        root = Path("/var/www/html/next")
        run_host_check = True
    elif case == "data_symlink":
        (root / "data").rmdir()
        (root / "data").symlink_to(tmp_path / "data-target", target_is_directory=True)
    elif case == "lock_symlink":
        (root / ".deploy.lock").unlink()
        (root / ".deploy.lock").symlink_to(tmp_path / "lock-target")
    elif case == "current_dangling":
        (root / "current").symlink_to(root / "releases" / "missing", target_is_directory=True)
    elif case == "current_outside_releases":
        outside = tmp_path / "outside-release"
        outside.mkdir()
        (root / "current").symlink_to(outside, target_is_directory=True)
    elif case == "current_missing_parent_traversal":
        (root / "releases" / RELEASE_SHA).mkdir()
        (root / "current").symlink_to(
            f"releases/missing/../{RELEASE_SHA}", target_is_directory=True
        )
    elif case == "current_temporary_release":
        (root / "releases" / f".tmp-{RELEASE_SHA}").mkdir()
        (root / "current").symlink_to(
            f"releases/.tmp-{RELEASE_SHA}", target_is_directory=True
        )
    elif case == "checksum_names_other_file":
        checksum_path = archive_path.with_name(archive_path.name + ".sha256")
        digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        archive_path.with_name("different.tar.gz").write_bytes(archive_path.read_bytes())
        checksum_path.write_text(f"{digest}  different.tar.gz\n")
    elif case == "checksum_digest_wrong":
        checksum_path = archive_path.with_name(archive_path.name + ".sha256")
        checksum_path.write_text(f"{'0' * 64}  {archive_path.name}\n")
    elif case == "sha_already_installed":
        (root / "releases" / RELEASE_SHA).mkdir()
        (root / "releases" / RELEASE_SHA / "marker").write_text("installed\n")
    elif case == "uppercase_sha_archive":
        archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA.upper())
        (root / "releases" / RELEASE_SHA).mkdir()
        (root / "releases" / RELEASE_SHA / "marker").write_text("installed\n")

    env, _ = _environment(tmp_path, root, user)
    env["MARCEDIT_NEXT_EXTRA_PROTECTED"] = str(protected)
    if run_host_check:
        before = _snapshot(tmp_path)
        result = _run_check_host(env)
    elif case == "lock_held":
        lock_path = root / ".deploy.lock"
        with lock_path.open("r+") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            before = _snapshot(tmp_path)
            try:
                result = _run_deploy(archive_path, env, timeout=5)
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    else:
        before = _snapshot(tmp_path)
        result = _run_deploy(archive_path, env)
        assert _snapshot(tmp_path) == before

    if run_host_check or case == "lock_held":
        assert _snapshot(tmp_path) == before
    assert result.returncode != 0, result.stdout + result.stderr
    _assert_sudo_calls(env)


@pytest.mark.parametrize("health_plan", ["ok", "503 then ok"])
def test_deploy_switches_to_healthy_release_and_backs_up_previous_data(
    tmp_path: Path, health_plan: str
) -> None:
    """Deploy switches current, starts B, and checks health; backup names A."""
    root = tmp_path / "service"
    _service_root(root)
    _prepare_previous_release(root)
    (root / "backups").rmdir()
    stale_link = root / f"current.new-{RELEASE_SHA}"
    stale_target = tmp_path / "stale-target"
    stale_target.mkdir()
    stale_link.symlink_to(stale_target, target_is_directory=True)
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    _set_health_plan(env, RELEASE_SHA, health_plan)

    result = _run_deploy(archive_path, env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert os.readlink(root / "current") == f"releases/{RELEASE_SHA}"
    assert not stale_link.exists()
    _assert_sudo_calls(env, [
        "stop",
        f"start releases/{RELEASE_SHA}",
    ])
    backups = list((root / "backups").iterdir())
    assert len(backups) == 1
    assert (backups[0] / "manifest").read_text() == f"{PREVIOUS_SHA}\n"
    assert (backups[0] / "data" / "a-only").read_text() == "keep this data\n"
    assert stat.S_IMODE((root / "backups").stat().st_mode) == 0o700
    assert _curl_call_count(env, RELEASE_SHA) == (2 if health_plan == "503 then ok" else 1)
    assert not Path(env["CURL_BAD_CALLS"]).exists()
    assert Path(env["CURL_ARG_CALLS"]).read_text().splitlines() == [
        "-q -sS -o /dev/null -w %{http_code} --max-time 5 "
        "http://127.0.0.1:8503/marcedit-next/api/v1/health"
    ] * (2 if health_plan == "503 then ok" else 1)


@pytest.mark.parametrize("failure", ["never_healthy", "start_fails"])
def test_failed_release_restores_previous_release_and_data(
    tmp_path: Path, failure: str
) -> None:
    """A failed release cannot leave its schema or rows on release A's data."""
    root = tmp_path / "service"
    _service_root(root)
    _prepare_previous_release(root)
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    if failure == "never_healthy":
        _set_health_plan(env, RELEASE_SHA, "never")
    else:
        env["SERVICE_FAIL_START_RELEASE"] = RELEASE_SHA

    result = _run_deploy(archive_path, env)

    assert result.returncode != 0
    assert Path(env["B_DATA_WRITES"]).read_text() == "written\n"
    assert os.readlink(root / "current") == f"releases/{PREVIOUS_SHA}"
    _assert_sudo_calls(env, [
        "stop",
        f"start releases/{RELEASE_SHA}",
        "stop",
        f"start releases/{PREVIOUS_SHA}",
    ])
    assert (root / "data" / "a-row").read_text() == "release A data\n"
    assert (root / "data" / "a-only").read_text() == "keep this data\n"
    assert not (root / "data" / "b-row").exists()
    assert not (root / "data" / "b-extra").exists()
    moved_data = list(root.glob("data.before-*"))
    assert len(moved_data) == 1
    assert (moved_data[0] / "b-row").read_text() == "B row\n"
    assert (moved_data[0] / "b-extra").read_text() == "B extra\n"
    assert Path(env["START_MARKERS"]).read_text().splitlines() == [
        "A marker",
        "A marker",
    ]
    backup = next((root / "backups").iterdir())
    assert (backup / "manifest").read_text() == f"{PREVIOUS_SHA}\n"
    if failure == "never_healthy":
        assert _curl_call_count(env, RELEASE_SHA) == 12
        curl_args = (
            "-q -sS -o /dev/null -w %{http_code} --max-time 5 "
            "http://127.0.0.1:8503/marcedit-next/api/v1/health"
        )
        assert Path(env["CURL_ARG_CALLS"]).read_text().splitlines() == [
            curl_args
        ] * 13
        assert Path(env["SLEEP_CALLS"]).read_text().splitlines() == ["5"] * 11
        assert not Path(env["CURL_BAD_CALLS"]).exists()
    else:
        assert _curl_call_count(env, RELEASE_SHA) == 0


@pytest.mark.parametrize("failure", ["a_unhealthy", "restore_fails"])
def test_failed_recovery_leaves_service_stopped_and_names_saved_data(
    tmp_path: Path, failure: str
) -> None:
    """Failed recovery stops service and keeps current aligned with its data."""
    root = tmp_path / "service"
    _service_root(root)
    _prepare_previous_release(root)
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    _set_health_plan(env, RELEASE_SHA, "never")
    fake_bin = Path(env["PATH"].split(os.pathsep)[0])
    if failure == "a_unhealthy":
        _set_health_plan(env, PREVIOUS_SHA, "never")
    else:
        _fail_restore_data_move(fake_bin)

    result = _run_deploy(archive_path, env)

    assert result.returncode != 0
    if failure == "a_unhealthy":
        _assert_sudo_calls(env, [
            "stop",
            f"start releases/{RELEASE_SHA}",
            "stop",
            f"start releases/{PREVIOUS_SHA}",
            "stop",
        ])
        assert os.readlink(root / "current") == f"releases/{PREVIOUS_SHA}"
        assert (root / "data" / "a-row").read_text() == "release A data\n"
    else:
        _assert_sudo_calls(env, [
            "stop",
            f"start releases/{RELEASE_SHA}",
            "stop",
        ])
        assert os.readlink(root / "current") == f"releases/{RELEASE_SHA}"
        assert (root / "data" / "b-row").read_text() == "B row\n"
        assert (root / "data" / "b-extra").read_text() == "B extra\n"
        assert "Unable to move current data" in result.stderr
        assert "data.restoring-" in result.stderr
    backup = next((root / "backups").iterdir())
    assert str(backup) in result.stderr
    if failure == "a_unhealthy":
        moved_data = next(root.glob("data.before-*"))
        assert str(moved_data) in result.stderr
        assert (moved_data / "b-row").is_file()


@pytest.mark.parametrize("failure", ["stop_refused", "switch_fails"])
def test_refused_stop_or_switch_keeps_previous_release_current(
    tmp_path: Path, failure: str
) -> None:
    """A refused stop or atomic-link failure never starts the new release."""
    root = tmp_path / "service"
    _service_root(root)
    _prepare_previous_release(root)
    (root / "backups").rmdir()
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    fake_bin = Path(env["PATH"].split(os.pathsep)[0])
    if failure == "stop_refused":
        env["SERVICE_FAIL_STOP"] = "1"
    else:
        _fail_current_switch(fake_bin)

    result = _run_deploy(archive_path, env)

    assert result.returncode != 0
    assert os.readlink(root / "current") == f"releases/{PREVIOUS_SHA}"
    assert (root / "releases" / RELEASE_SHA).is_dir()
    if failure == "stop_refused":
        _assert_sudo_calls(env, ["stop"])
        assert not (root / "backups").exists()
        assert "another deploy needs a new SHA" in result.stderr
    else:
        _assert_sudo_calls(env, [
            "stop",
            f"start releases/{PREVIOUS_SHA}",
        ])
        backup = next((root / "backups").iterdir())
        assert (backup / "manifest").read_text() == f"{PREVIOUS_SHA}\n"
        assert _curl_call_count(env, PREVIOUS_SHA) == 1


def test_first_deploy_health_failure_quarantines_data_and_removes_current(
    tmp_path: Path,
) -> None:
    """A failed first release is stopped and leaves a fresh private data directory."""
    root = tmp_path / "service"
    _service_root(root)
    (root / "data" / "first-deploy-data").write_text("preserve failed state\n")
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    _set_health_plan(env, RELEASE_SHA, "never")

    result = _run_deploy(archive_path, env)

    assert result.returncode != 0
    _assert_sudo_calls(env, [f"start releases/{RELEASE_SHA}", "stop"])
    assert not (root / "current").exists()
    failed_data = next(root.glob("data.failed-*"))
    assert (failed_data / "first-deploy-data").read_text() == "preserve failed state\n"
    assert (failed_data / "b-row").is_file()
    assert list((root / "data").iterdir()) == []
    assert stat.S_IMODE((root / "data").stat().st_mode) == 0o700
    assert not list((root / "backups").iterdir())


def test_release_installs_directly_and_venv_survives_rename(tmp_path: Path) -> None:
    """A checked release is self-contained and its venv works at the final path."""
    protected = tmp_path / "protected"
    protected.mkdir()
    root = tmp_path / "protected-next"
    _service_root(root)
    archive_path = _release_archive(tmp_path)
    env, _ = _environment(tmp_path, root)
    env["MARCEDIT_NEXT_EXTRA_PROTECTED"] = str(protected)
    stale_temp = root / "releases" / f".tmp-{RELEASE_SHA}"
    stale_temp.mkdir()
    (stale_temp / "stray").write_text("interrupted install\n")

    result = _run_deploy(archive_path, env)

    assert result.returncode == 0, result.stdout + result.stderr
    release = root / "releases" / RELEASE_SHA
    assert (release / "requirements-api.txt").is_file()
    assert (release / "frontend/dist/index.html").read_text() == "release frontend\n"
    assert not list((root / "releases").glob(".tmp-*"))
    assert not (stale_temp / "stray").exists()
    python = release / ".venv/bin/python"
    probe = "import pathlib, pip, sys; print(sys.prefix); print(pathlib.Path(pip.__file__).resolve())"
    result = subprocess.run(
        [str(python), "-I", "-c", probe],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    prefix, pip_path = result.stdout.splitlines()
    assert Path(prefix) == (release / ".venv").resolve()
    assert Path(pip_path).is_relative_to((release / ".venv").resolve())
    _assert_sudo_calls(env, [f"start releases/{RELEASE_SHA}"])
    assert os.readlink(root / "current") == f"releases/{RELEASE_SHA}"
    assert _curl_call_count(env, RELEASE_SHA) == 1
    assert not Path(env["CURL_BAD_CALLS"]).exists()


def test_offline_requirement_failure_removes_temporary_release(tmp_path: Path) -> None:
    """A dependency failure cannot leave a partial release for a later switch."""
    root = tmp_path / "service"
    _service_root(root)
    archive_path = _release_archive(
        tmp_path, "task279-package-that-does-not-exist==999999.0"
    )
    env, _ = _environment(tmp_path, root)

    result = _run_deploy(archive_path, env)

    assert result.returncode != 0
    assert not list((root / "releases").glob(".tmp-*"))
    assert not (root / "releases" / RELEASE_SHA).exists()
    _assert_sudo_calls(env)


def _run_next_function(env: dict, function: str, *args: str, umask_000: bool = False):
    prefix = "umask 000; " if umask_000 else ""
    script = prefix + 'source "$1"; action="$2"; shift 2; "$action" "$@"'
    return subprocess.run(
        ["bash", "-c", script, "_", str(COMMON_SCRIPT), function, *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


def _freeze_next_time(fake_bin: Path) -> None:
    command = fake_bin / "date"
    command.write_text("#!/bin/sh\nprintf '%s\\n' '20261203T120000Z'\n")
    command.chmod(0o755)


def _fail_after_copying_first_file(fake_bin: Path) -> None:
    command = fake_bin / "cp"
    command.write_text(
        "#!/bin/sh\n"
        "source=$3\n"
        "destination=$4\n"
        "case \"$destination\" in */) target=\"${destination}data\" ;; *) target=\"$destination\" ;; esac\n"
        "if [ -n \"${CP_MANIFEST_STATE_FILE:-}\" ]; then\n"
        "    if [ -e \"$destination/manifest\" ]; then state=present; else state=absent; fi\n"
        "    printf '%s\\n' \"$state\" > \"$CP_MANIFEST_STATE_FILE\"\n"
        "fi\n"
        "mkdir -p \"$target\" || exit 2\n"
        "/bin/cp -a \"$source/first\" \"$target/\" || exit 3\n"
        "if [ -n \"${CP_PARTIAL_STATE_FILE:-}\" ]; then\n"
        "    printf 'written\\n' > \"$CP_PARTIAL_STATE_FILE\"\n"
        "fi\n"
        "exit 1\n"
    )
    command.chmod(0o755)


def test_backup_restore_preserves_wal_and_replaces_all_data(tmp_path: Path) -> None:
    """A restore uses the complete saved state, including SQLite's uncheckpointed WAL."""
    root = tmp_path / "service"
    _service_root(root)
    (root / "releases" / RELEASE_SHA).mkdir()
    env, _ = _environment(tmp_path, root)
    database = root / "data" / "marcedit.db"
    create_wal_database = (
        "import os, sqlite3, sys\n"
        "connection = sqlite3.connect(sys.argv[1])\n"
        "connection.execute('PRAGMA journal_mode=WAL')\n"
        "connection.execute('PRAGMA wal_autocheckpoint=0')\n"
        "connection.execute('CREATE TABLE items (value TEXT)')\n"
        "connection.commit()\n"
        "connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')\n"
        "connection.execute('INSERT INTO items VALUES (?)', ('wal-only',))\n"
        "connection.commit()\n"
        "os._exit(0)\n"
    )
    subprocess.run(
        [sys.executable, "-c", create_wal_database, str(database)],
        check=True,
        timeout=15,
    )
    source_wal = Path(str(database) + "-wal").read_bytes()
    source_shm = Path(str(database) + "-shm").read_bytes()
    assert source_wal

    scratch_database = tmp_path / "main-only.db"
    shutil.copy2(database, scratch_database)
    with sqlite3.connect(scratch_database) as connection:
        assert connection.execute("SELECT value FROM items").fetchall() == []

    backup_result = _run_next_function(env, "backup_data", RELEASE_SHA)
    assert backup_result.returncode == 0, backup_result.stdout + backup_result.stderr
    backup = next((root / "backups").iterdir())
    assert backup_result.stdout == f"{backup.name}\n"
    assert (backup / "manifest").read_text() == f"{RELEASE_SHA}\n"
    saved_wal = (backup / "data" / "marcedit.db-wal").read_bytes()
    saved_shm = (backup / "data" / "marcedit.db-shm").read_bytes()
    assert saved_wal == source_wal
    assert saved_shm == source_shm

    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO items VALUES (?)", ("after-backup",))
        connection.commit()
    (root / "data" / "after-backup.txt").write_text("remove me\n")

    restore_result = _run_next_function(env, "restore_data", backup.name)
    assert restore_result.returncode == 0, restore_result.stdout + restore_result.stderr
    moved_data = Path(restore_result.stdout.rstrip("\n"))
    assert restore_result.stdout == f"{moved_data}\n"
    assert moved_data.parent == root
    assert moved_data.name.startswith("data.before-")
    assert moved_data.is_dir()
    restored_database = root / "data" / "marcedit.db"
    assert Path(str(restored_database) + "-wal").read_bytes() == saved_wal
    assert Path(str(restored_database) + "-shm").read_bytes() == saved_shm
    assert not (root / "data" / "after-backup.txt").exists()
    with sqlite3.connect(restored_database) as connection:
        assert connection.execute("SELECT value FROM items").fetchall() == [
            ("wal-only",)
        ]

    previous_data_paths = set(root.glob("data.before-*"))
    shutil.rmtree(root / "data")
    restore_without_current_data = _run_next_function(env, "restore_data", backup.name)
    assert restore_without_current_data.returncode == 0, (
        restore_without_current_data.stdout + restore_without_current_data.stderr
    )
    assert restore_without_current_data.stdout == ""
    assert set(root.glob("data.before-*")) == previous_data_paths
    assert (root / "data" / "marcedit.db").is_file()


def test_backup_and_restore_keep_private_modes_under_zero_umask(tmp_path: Path) -> None:
    """Copying data preserves its private directory and file modes regardless of umask."""
    root = tmp_path / "service"
    _service_root(root)
    (root / "releases" / RELEASE_SHA).mkdir()
    private_dir = root / "data" / "private"
    private_dir.mkdir()
    private_file = private_dir / "record.txt"
    private_file.write_text("private\n")
    (root / "data").chmod(0o700)
    private_dir.chmod(0o700)
    private_file.chmod(0o600)
    env, _ = _environment(tmp_path, root)

    backup_result = _run_next_function(env, "backup_data", RELEASE_SHA, umask_000=True)
    assert backup_result.returncode == 0, backup_result.stdout + backup_result.stderr
    backup = next((root / "backups").iterdir())
    assert stat.S_IMODE(backup.stat().st_mode) == 0o700
    assert stat.S_IMODE((backup / "data").stat().st_mode) == 0o700
    assert stat.S_IMODE((backup / "data" / "private").stat().st_mode) == 0o700
    assert (
        stat.S_IMODE((backup / "data" / "private" / "record.txt").stat().st_mode)
        == 0o600
    )

    restore_result = _run_next_function(env, "restore_data", backup.name, umask_000=True)
    assert restore_result.returncode == 0, restore_result.stdout + restore_result.stderr
    assert stat.S_IMODE((root / "data").stat().st_mode) == 0o700
    assert stat.S_IMODE((root / "data" / "private").stat().st_mode) == 0o700
    assert (
        stat.S_IMODE((root / "data" / "private" / "record.txt").stat().st_mode)
        == 0o600
    )


def test_failed_backup_cleans_partial_and_refuses_existing_name(tmp_path: Path) -> None:
    """A failed copy leaves no partial backup and never overwrites a prior one."""
    root = tmp_path / "service"
    _service_root(root)
    (root / "releases" / RELEASE_SHA).mkdir()
    env, _ = _environment(tmp_path, root)
    fake_bin = Path(env["PATH"].split(os.pathsep)[0])
    _freeze_next_time(fake_bin)
    _fail_after_copying_first_file(fake_bin)
    manifest_state = tmp_path / "manifest-state"
    partial_state = tmp_path / "partial-state"
    env["CP_MANIFEST_STATE_FILE"] = str(manifest_state)
    env["CP_PARTIAL_STATE_FILE"] = str(partial_state)

    data_dir = root / "data"
    data_dir.rmdir()
    data_dir.write_text("not a directory\n")
    result = _run_next_function(env, "backup_data", RELEASE_SHA)
    assert result.returncode != 0
    assert not list((root / "backups").iterdir())
    assert not manifest_state.exists()
    assert not partial_state.exists()
    data_dir.unlink()
    data_dir.mkdir()
    (data_dir / "first").write_text("first\n")
    (data_dir / "second").write_text("second\n")

    result = _run_next_function(env, "backup_data", RELEASE_SHA)
    assert result.returncode != 0
    partial_backup = root / "backups" / "20261203T120000Z"
    assert manifest_state.read_text() == "absent\n"
    assert partial_state.read_text() == "written\n"
    assert not partial_backup.exists()
    assert not (partial_backup / "manifest").exists()

    existing_backup = root / "backups" / "20261203T120000Z"
    existing_backup.mkdir(mode=0o700)
    (existing_backup / "marker").write_bytes(b"leave unchanged\n")
    before = _snapshot(root / "backups")
    result = _run_next_function(env, "backup_data", RELEASE_SHA)
    assert result.returncode != 0
    assert _snapshot(root / "backups") == before


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "traversal",
        "symlink_out",
        "no_manifest",
        "manifest_symlink",
        "two_lines",
        "unknown_release",
        "data_symlink",
        "data_missing",
    ],
)
def test_check_backup_refuses_invalid_backup_layout(tmp_path: Path, case: str) -> None:
    root = tmp_path / "service"
    _service_root(root)
    (root / "releases" / RELEASE_SHA).mkdir()
    backup_name = "backup"
    backup = root / "backups" / backup_name
    if case not in {"missing", "traversal", "symlink_out"}:
        backup.mkdir()
        (backup / "data").mkdir()
        (backup / "manifest").write_text(f"{RELEASE_SHA}\n")
    if case == "traversal":
        traversal_backup = root / "x"
        (traversal_backup / "data").mkdir(parents=True)
        (traversal_backup / "manifest").write_text(f"{RELEASE_SHA}\n")
        backup_name = "../x"
    elif case == "symlink_out":
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "data").mkdir()
        (outside / "manifest").write_text(f"{RELEASE_SHA}\n")
        backup.symlink_to(outside, target_is_directory=True)
    elif case == "no_manifest":
        (backup / "manifest").unlink()
    elif case == "manifest_symlink":
        (backup / "manifest").unlink()
        target = tmp_path / "manifest-target"
        target.write_text(f"{RELEASE_SHA}\n")
        (backup / "manifest").symlink_to(target)
    elif case == "two_lines":
        (backup / "manifest").write_text(f"{RELEASE_SHA}\n{RELEASE_SHA}\n")
    elif case == "unknown_release":
        (backup / "manifest").write_text(f"{'b' * 40}\n")
    elif case == "data_symlink":
        (backup / "data").rmdir()
        outside_data = tmp_path / "outside-data"
        outside_data.mkdir()
        (backup / "data").symlink_to(outside_data, target_is_directory=True)
    elif case == "data_missing":
        shutil.rmtree(backup / "data")

    env, _ = _environment(tmp_path, root)
    result = _run_next_function(env, "check_backup", backup_name)
    assert result.returncode != 0, result.stdout + result.stderr


def test_failed_restore_keeps_old_data_and_backup_locations(tmp_path: Path) -> None:
    """A partial restore failure names and preserves the prior data and source backup."""
    root = tmp_path / "service"
    _service_root(root)
    (root / "releases" / RELEASE_SHA).mkdir()
    (root / "data" / "first").write_text("old first\n")
    (root / "data" / "second").write_text("old second\n")
    backup = root / "backups" / "saved"
    backup.mkdir()
    (backup / "data").mkdir()
    (backup / "data" / "first").write_text("saved first\n")
    (backup / "data" / "second").write_text("saved second\n")
    (backup / "manifest").write_text(f"{RELEASE_SHA}\n")
    backup_before = _snapshot(backup)
    old_data_before = _snapshot(root / "data")
    env, _ = _environment(tmp_path, root)
    fake_bin = Path(env["PATH"].split(os.pathsep)[0])
    _freeze_next_time(fake_bin)
    _fail_after_copying_first_file(fake_bin)

    result = _run_next_function(env, "restore_data", backup.name)

    restoring_data = root / "data.restoring-20261203T120000Z"
    assert result.returncode != 0
    assert f"data is unchanged at {root / 'data'}" in result.stderr
    assert str(backup) in result.stderr
    assert str(restoring_data) not in result.stderr
    assert _snapshot(root / "data") == old_data_before
    assert not restoring_data.exists()
    assert _snapshot(backup) == backup_before


def test_rollback_restores_named_release_and_data_and_blocks_same_sha_deploy(
    tmp_path: Path,
) -> None:
    """A named backup restores A and an installed B SHA cannot be reused to roll forward."""
    root = tmp_path / "service"
    _service_root(root)
    env, _ = _environment(tmp_path, root)
    archive_a = _release_archive(tmp_path, release_sha=PREVIOUS_SHA)
    archive_b = _release_archive(tmp_path, release_sha=RELEASE_SHA)

    deploy_a = _run_deploy(archive_a, env)
    assert deploy_a.returncode == 0, deploy_a.stdout + deploy_a.stderr
    (root / "data" / "a-row").write_text("release A data\n")
    (root / "data" / "a-only").write_text("keep this data\n")
    (root / "data" / "start-marker").write_text("A marker\n")

    deploy_b = _run_deploy(archive_b, env)
    assert deploy_b.returncode == 0, deploy_b.stdout + deploy_b.stderr
    backups = list((root / "backups").iterdir())
    assert len(backups) == 1
    backup = backups[0]
    assert (backup / "manifest").read_text() == f"{PREVIOUS_SHA}\n"

    later_backup = root / "backups" / "later-backup"
    later_backup.mkdir()
    shutil.copytree(root / "data", later_backup / "data")
    (later_backup / "manifest").write_text(f"{RELEASE_SHA}\n")
    assert (backup / "data" / "a-row").read_text() == "release A data\n"
    assert (later_backup / "data" / "b-row").read_text() == "B row\n"

    rollback = _run_rollback(backup.name, env)

    assert rollback.returncode == 0, rollback.stdout + rollback.stderr
    assert f"current is {PREVIOUS_SHA}" in rollback.stdout
    assert "newer release cannot be deployed again" in rollback.stdout
    assert "use a new SHA to roll forward" in rollback.stdout
    assert os.readlink(root / "current") == f"releases/{PREVIOUS_SHA}"
    assert (root / "data" / "a-row").read_text() == "release A data\n"
    assert (root / "data" / "a-only").read_text() == "keep this data\n"
    assert not (root / "data" / "b-row").exists()
    assert Path(env["START_MARKERS"]).read_text().splitlines() == [
        "missing",
        "A marker",
        "A marker",
    ]
    assert _curl_call_count(env, PREVIOUS_SHA) == 2

    before = _snapshot(root)
    redeploy_b = _run_deploy(archive_b, env)

    assert redeploy_b.returncode != 0
    assert "already installed" in redeploy_b.stderr
    assert _snapshot(root) == before
    _assert_sudo_calls(
        env,
        [
            f"start releases/{PREVIOUS_SHA}",
            "stop",
            f"start releases/{RELEASE_SHA}",
            "stop",
            f"start releases/{PREVIOUS_SHA}",
        ],
    )
    assert not Path(env["CURL_BAD_CALLS"]).exists()


@pytest.mark.parametrize("case", ["bad_backup", "wrong_user"])
def test_rollback_refusals_leave_the_tree_unchanged_and_never_use_sudo(
    tmp_path: Path, case: str
) -> None:
    """Bad authorization, backup, or shared lock refuses rollback before service commands."""
    root = tmp_path / "service"
    _service_root(root)
    for release_sha in (PREVIOUS_SHA, RELEASE_SHA):
        (root / "releases" / release_sha).mkdir()
    (root / "current").symlink_to(f"releases/{RELEASE_SHA}")
    (root / "data" / "b-row").write_text("release B data\n")
    backup = root / "backups" / "before-b"
    backup.mkdir()
    (backup / "data").mkdir()
    (backup / "data" / "a-row").write_text("release A data\n")
    (backup / "manifest").write_text(f"{PREVIOUS_SHA}\n")
    user = "someone-else" if case == "wrong_user" else "marcedit-next"
    env, _ = _environment(tmp_path, root, user)
    backup_name = "missing" if case == "bad_backup" else backup.name
    before = _snapshot(root)

    result = _run_rollback(backup_name, env)

    assert result.returncode != 0, result.stdout + result.stderr
    assert _snapshot(root) == before
    _assert_sudo_calls(env)


def test_rollback_refuses_while_deploy_holds_lock_at_stop(tmp_path: Path) -> None:
    """A rollback cannot pass the shared lock while deploy is paused in its stop command."""
    root = tmp_path / "service"
    _service_root(root)
    _prepare_previous_release(root)
    archive_path = _release_archive(tmp_path, release_sha=RELEASE_SHA)
    env, _ = _environment(tmp_path, root)
    env["SUDO_PAUSE_STOP"] = "1"
    paused_path = Path(env["SUDO_STOP_PAUSED"])
    release_path = Path(env["SUDO_STOP_RELEASE"])
    deploy = subprocess.Popen(
        ["bash", str(DEPLOY_SCRIPT), str(archive_path)],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        deadline = time.monotonic() + 60
        while not paused_path.exists() and deploy.poll() is None:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        assert paused_path.exists(), "deploy did not pause in the sudo stop stand-in"
        before = _snapshot(root)
        calls_before = Path(env["SUDO_CALLS"]).read_text().splitlines()

        rollback = _run_rollback("before-b", env, timeout=5)

        assert rollback.returncode != 0
        assert "Another deployment holds" in rollback.stderr
        assert _snapshot(root) == before
        assert Path(env["SUDO_CALLS"]).read_text().splitlines() == calls_before
        assert not Path(env["SUDO_REJECTED"]).exists()
    finally:
        release_path.touch()
        deploy_stdout, deploy_stderr = deploy.communicate(timeout=60)

    assert deploy.returncode == 0, deploy_stdout + deploy_stderr
    _assert_sudo_calls(env, ["stop", f"start releases/{RELEASE_SHA}"])


def test_rollback_health_failure_stops_service_and_names_backup_and_moved_data(
    tmp_path: Path,
) -> None:
    """An unhealthy restored release remains stopped with both data locations identified."""
    root = tmp_path / "service"
    _service_root(root)
    for release_sha in (PREVIOUS_SHA, RELEASE_SHA):
        (root / "releases" / release_sha).mkdir()
    (root / "current").symlink_to(f"releases/{RELEASE_SHA}")
    (root / "data" / "b-row").write_text("release B data\n")
    backup = root / "backups" / "before-b"
    backup.mkdir()
    (backup / "data").mkdir()
    (backup / "data" / "a-row").write_text("release A data\n")
    (backup / "data" / "start-marker").write_text("A marker\n")
    (backup / "manifest").write_text(f"{PREVIOUS_SHA}\n")
    env, _ = _environment(tmp_path, root)
    _set_health_plan(env, PREVIOUS_SHA, "never")

    result = _run_rollback(backup.name, env)

    assert result.returncode != 0
    _assert_sudo_calls(
        env,
        ["stop", f"start releases/{PREVIOUS_SHA}", "stop"],
    )
    assert os.readlink(root / "current") == f"releases/{PREVIOUS_SHA}"
    assert (root / "data" / "a-row").read_text() == "release A data\n"
    moved_data = next(root.glob("data.before-*"))
    assert (moved_data / "b-row").read_text() == "release B data\n"
    assert str(backup) in result.stderr
    assert str(moved_data) in result.stderr
    assert f"current points to releases/{PREVIOUS_SHA}" in result.stderr
    assert f"data path exists at {root / 'data'}" in result.stderr
    assert "service is stopped" in result.stderr
    assert _curl_call_count(env, PREVIOUS_SHA) == 12
    assert not Path(env["CURL_BAD_CALLS"]).exists()
