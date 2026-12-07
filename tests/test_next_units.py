"""Tests for the second service's deployment units."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def _deploy_file(path: str) -> str:
    """Skip only in build images that omit deploy/ entirely."""
    if not Path("deploy").exists():
        pytest.skip(f"{path} not in build context (running inside the built image)")
    return Path(path).read_text()


def _unit_values(unit: str, section: str, name: str) -> list[str]:
    values = []
    current_section = None
    for line in unit.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1]
        elif current_section == section and line and not line.startswith("#"):
            key, separator, value = line.partition("=")
            if separator and key.strip() == name:
                values.append(value.strip())
    return values


def _env_values(example: str) -> dict[str, str]:
    values = {}
    for line in example.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, value = line.split("=", 1)
            values[name] = value
    return values


def test_next_service_unit_and_environment_are_isolated():
    """The API runs with only its own writable data and production config."""
    unit = _deploy_file("deploy/next/marcedit-next.service")
    example = _deploy_file("deploy/next/marcedit-next.env.example")
    env = _env_values(example)

    assert _unit_values(unit, "Service", "User") == ["marcedit-next"]
    assert _unit_values(unit, "Service", "Group") == ["marcedit-next"]
    assert _unit_values(unit, "Service", "WorkingDirectory") == ["/opt/marcedit-next/current"]
    assert _unit_values(unit, "Service", "EnvironmentFile") == ["/etc/marcedit-next.env"]
    assert _unit_values(unit, "Service", "ExecStart") == [
        "/opt/marcedit-next/current/.venv/bin/python -m marcedit_web.api"
    ]
    assert _unit_values(unit, "Service", "ReadWritePaths") == [env["MARCEDIT_WEB_DATA_ROOT"]]
    assert _unit_values(unit, "Service", "InaccessiblePaths") == ["-/var/www/html/marcedit-web"]
    assert _unit_values(unit, "Unit", "AssertPathIsSymbolicLink") == [
        "!/opt/marcedit-next/data"
    ]
    assert _unit_values(unit, "Service", "NoNewPrivileges") == ["true"]
    assert _unit_values(unit, "Service", "ProtectSystem") == ["strict"]
    assert _unit_values(unit, "Service", "ProtectHome") == ["true"]
    assert _unit_values(unit, "Service", "PrivateTmp") == ["true"]
    assert _unit_values(unit, "Service", "Restart") == ["on-failure"]
    assert _unit_values(unit, "Service", "RestartSec") == ["5"]
    assert _unit_values(unit, "Install", "WantedBy") == ["multi-user.target"]

    assert env["MARCEDIT_WEB_DATA_ROOT"] == "/opt/marcedit-next/data"
    assert env["MARCEDIT_WEB_PUBLIC_URL"] == "https://libtools2.smith.edu/marcedit-next/"
    assert env["MARCEDIT_WEB_PROD"] == "1"
    assert env["MARCEDIT_WEB_PROXY_SECRET"] == "REPLACE_WITH_GENERATED_SECRET"
    assert "openssl rand -hex 32" in example
    assert env["MARCEDIT_WEB_ADMIN_EMAILS"] == "REPLACE_WITH_ADMIN_EMAIL@example.edu"
    assert not any("HOST" in name or name.endswith("PORT") for name in env)
    assert not _unit_values(unit, "Service", "Environment")


def test_next_sudoers_has_only_the_required_rules():
    """The service account can control only its own unit lifecycle."""
    sudoers = _deploy_file("deploy/next/marcedit-next.sudoers")
    active = [
        line.strip()
        for line in sudoers.splitlines()
        if line.strip() and not line.startswith("# ")
    ]

    assert active == [
        "marcedit-next ALL=(root) NOPASSWD: /bin/systemctl stop marcedit-next.service",
        "marcedit-next ALL=(root) NOPASSWD: /bin/systemctl start marcedit-next.service",
        "roconnell ALL=(marcedit-next) NOPASSWD: ALL",
    ]


@pytest.mark.parametrize(
    (
        "answers",
        "expected_probes",
        "expected_sleeps",
        "expected_systemctl",
        "expected_last_code",
    ),
    [
        (
            "503 0\n503 0\n503 0\n",
            3,
            2,
            ["systemctl try-restart marcedit-next.service"],
            "503",
        ),
        (
            "000 7\n000 7\n000 7\n",
            3,
            2,
            ["systemctl try-restart marcedit-next.service"],
            "000",
        ),
        (
            "503 0\n503 0\n200 28\n",
            3,
            2,
            ["systemctl try-restart marcedit-next.service"],
            "200",
        ),
        ("503 0\n200 0\n", 2, 1, [], None),
    ],
)
def test_next_watchdog_retries_and_only_restarts_after_three_failures(
    tmp_path,
    answers,
    expected_probes,
    expected_sleeps,
    expected_systemctl,
    expected_last_code,
):
    """A healthy response stops retries; repeated failures try-restart once."""
    script = "deploy/next/marcedit-next-watchdog.sh"
    _deploy_file(script)
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    call_log = tmp_path / "calls.log"
    call_log.touch()
    curl_answers = tmp_path / "curl-answers"
    curl_answers.write_text(answers)
    curl_count = tmp_path / "curl-count"
    curl_args_dir = tmp_path / "curl-args"
    curl_args_dir.mkdir()
    curl_stub = stub_dir / "curl"
    curl_stub.write_text(
        "#!/bin/sh\n"
        "call=0\n"
        "if [ -f \"$CURL_COUNT\" ]; then call=$(cat \"$CURL_COUNT\"); fi\n"
        "call=$((call + 1))\n"
        "printf '%s\\n' \"$call\" > \"$CURL_COUNT\"\n"
        "printf 'curl\\n' >> \"$CALL_LOG\"\n"
        "args_file=\"$CURL_ARGS_DIR/$call\"\n"
        ": > \"$args_file\"\n"
        "for arg do printf '%s\\n' \"$arg\" >> \"$args_file\"; done\n"
        "answer=$(sed -n \"${call}p\" \"$CURL_ANSWERS\")\n"
        "code=${answer%% *}\n"
        "status=${answer##* }\n"
        "printf '%s' \"$code\"\n"
        "exit \"$status\"\n"
    )
    systemctl_stub = stub_dir / "systemctl"
    systemctl_stub.write_text(
        "#!/bin/sh\nprintf 'systemctl %s\\n' \"$*\" >> \"$CALL_LOG\"\n"
    )
    sleep_stub = stub_dir / "sleep"
    sleep_stub.write_text("#!/bin/sh\nprintf 'sleep %s\\n' \"$*\" >> \"$CALL_LOG\"\n")
    for stub in (curl_stub, systemctl_stub, sleep_stub):
        stub.chmod(0o755)

    env = {
        "PATH": f"{stub_dir}:/usr/bin:/bin",
        "CALL_LOG": str(call_log),
        "CURL_ANSWERS": str(curl_answers),
        "CURL_COUNT": str(curl_count),
        "CURL_ARGS_DIR": str(curl_args_dir),
    }
    result = subprocess.run(
        [script], env=env, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0

    calls = call_log.read_text().splitlines()
    curl_calls = [line for line in calls if line == "curl"]
    sleep_calls = [line for line in calls if line.startswith("sleep ")]
    systemctl_calls = [line for line in calls if line.startswith("systemctl ")]
    expected_call_order = []
    for probe in range(expected_probes):
        expected_call_order.append("curl")
        if probe < expected_sleeps:
            expected_call_order.append("sleep")
    expected_call_order.extend(["systemctl"] * len(expected_systemctl))
    assert [call.split(maxsplit=1)[0] for call in calls] == expected_call_order
    assert len(curl_calls) == expected_probes
    expected_curl_args = [
        "-q",
        "-sS",
        "-o",
        "/dev/null",
        "-m",
        "10",
        "--noproxy",
        "*",
        "-w",
        "%{http_code}",
        "http://127.0.0.1:8503/marcedit-next/api/v1/health",
    ]
    for probe in range(1, expected_probes + 1):
        assert (curl_args_dir / str(probe)).read_text().splitlines() == expected_curl_args
    assert sleep_calls == ["sleep 10"] * expected_sleeps
    assert systemctl_calls == expected_systemctl
    if expected_last_code is None:
        assert "last HTTP code" not in result.stderr
    else:
        assert f"last HTTP code: {expected_last_code}" in result.stderr


def test_next_watchdog_service_and_timer_use_the_installed_path():
    service = _deploy_file("deploy/next/marcedit-next-watchdog.service")
    timer = _deploy_file("deploy/next/marcedit-next-watchdog.timer")

    assert _unit_values(service, "Service", "Type") == ["oneshot"]
    assert _unit_values(service, "Service", "User") == ["root"]
    assert _unit_values(service, "Service", "ExecStart") == [
        "/usr/local/libexec/marcedit-next-watchdog"
    ]
    assert _unit_values(timer, "Timer", "OnBootSec") == ["2min"]
    assert _unit_values(timer, "Timer", "OnUnitActiveSec") == ["2min"]
    assert _unit_values(timer, "Install", "WantedBy") == ["timers.target"]
