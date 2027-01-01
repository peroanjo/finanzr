from __future__ import annotations

import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
SETUP_SCRIPT = ROOT / "scripts" / "setup.sh"
RELEASE_COMPOSE = ROOT / "compose.release.yaml"


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key] = value
    return values


def run_setup(tmp_path: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "sh",
            str(SETUP_SCRIPT),
            "--dir",
            str(tmp_path),
            "--compose-source",
            str(RELEASE_COMPOSE),
            "--non-interactive",
            "--no-start",
            *extra_args,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_setup_script_generates_valid_local_env_and_fernet_key(tmp_path: Path) -> None:
    target = tmp_path / "install"
    result = run_setup(target, "--mode", "local", "--port", "8095")

    assert result.returncode == 0, result.stderr
    env_path = target / ".env"
    compose_path = target / "compose.release.yaml"
    assert env_path.is_file()
    assert compose_path.is_file()
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600

    env = parse_env_file(env_path)
    assert env["FINANZR_IMAGE_TAG"] == "latest"
    assert env["FINANZR_BIND_ADDRESS"] == "127.0.0.1"
    assert env["FINANZR_PORT"] == "8095"
    assert env["FINANZR_LAN_MODE"] == "1"
    assert env["FINANZR_FORWARDED_PROTO"] == "http"
    assert env["DJANGO_ALLOWED_HOSTS"] == "localhost,127.0.0.1"
    assert env["DJANGO_CSRF_TRUSTED_ORIGINS"] == "http://localhost:8095,http://127.0.0.1:8095"
    assert len(env["POSTGRES_PASSWORD"]) >= 32
    assert len(env["DJANGO_SECRET_KEY"]) >= 64
    assert env["DJANGO_SECRET_KEY"] != env["POSTGRES_PASSWORD"]

    fernet = Fernet(env["EXTERNAL_CREDENTIALS_KEY"].encode("ascii"))
    token = fernet.encrypt(b"synthetic-backup-check")
    assert fernet.decrypt(token) == b"synthetic-backup-check"


def test_setup_script_supports_lan_and_https_modes(tmp_path: Path) -> None:
    lan_dir = tmp_path / "lan"
    lan_result = run_setup(lan_dir, "--mode", "lan", "--host", "192.0.2.10", "--port", "8080")
    assert lan_result.returncode == 0, lan_result.stderr
    lan_env = parse_env_file(lan_dir / ".env")
    assert lan_env["FINANZR_BIND_ADDRESS"] == "0.0.0.0"
    assert lan_env["FINANZR_LAN_MODE"] == "1"
    assert lan_env["FINANZR_FORWARDED_PROTO"] == "http"
    assert "192.0.2.10" in lan_env["DJANGO_ALLOWED_HOSTS"].split(",")
    assert "http://192.0.2.10:8080" in lan_env["DJANGO_CSRF_TRUSTED_ORIGINS"].split(",")

    https_dir = tmp_path / "https"
    https_result = run_setup(
        https_dir,
        "--mode",
        "https",
        "--host",
        "finanzr.example.test",
        "--port",
        "8080",
        "--tag",
        "v1.0.0",
    )
    assert https_result.returncode == 0, https_result.stderr
    https_env = parse_env_file(https_dir / ".env")
    assert https_env["FINANZR_IMAGE_TAG"] == "v1.0.0"
    assert https_env["FINANZR_BIND_ADDRESS"] == "127.0.0.1"
    assert https_env["FINANZR_LAN_MODE"] == "0"
    assert https_env["FINANZR_FORWARDED_PROTO"] == "https"
    assert https_env["DJANGO_ALLOWED_HOSTS"] == "finanzr.example.test"
    assert https_env["DJANGO_CSRF_TRUSTED_ORIGINS"] == "https://finanzr.example.test"


def test_setup_script_preserves_existing_env_without_force(tmp_path: Path) -> None:
    target = tmp_path / "existing"
    first = run_setup(target, "--mode", "local")
    assert first.returncode == 0, first.stderr
    original_content = (target / ".env").read_text(encoding="utf-8")

    second = run_setup(target, "--mode", "local")
    assert second.returncode != 0
    assert (target / ".env").read_text(encoding="utf-8") == original_content

    forced = run_setup(target, "--mode", "local", "--force")
    assert forced.returncode == 0, forced.stderr
    assert (target / ".env").read_text(encoding="utf-8") != original_content


@pytest.mark.parametrize(
    "args",
    [
        ("--mode", "https"),
        ("--mode", "local", "--port", "not-a-port"),
        ("--mode", "local", "--port", "70000"),
        ("--mode", "invalid"),
    ],
)
def test_setup_script_rejects_invalid_arguments(tmp_path: Path, args: tuple[str, ...]) -> None:
    result = run_setup(tmp_path / "invalid", *args)
    assert result.returncode != 0


def test_release_compose_is_self_contained_and_hardened() -> None:
    data = yaml.safe_load(RELEASE_COMPOSE.read_text(encoding="utf-8"))
    services = data["services"]
    assert set(services) == {"db", "migrate", "backend", "web"}

    for service_name, service in services.items():
        assert "build" not in service, f"{service_name} should use prebuilt images"
        assert "env_file" not in service, f"{service_name} should not require an external env_file"
        assert "no-new-privileges:true" in service.get("security_opt", [])
        assert "ALL" in service.get("cap_drop", [])

    assert services["migrate"]["restart"] == "no"
    assert services["migrate"]["read_only"] is True
    assert services["backend"]["read_only"] is True
    assert services["web"]["read_only"] is True
    assert services["backend"]["depends_on"]["migrate"]["condition"] == (
        "service_completed_successfully"
    )
    assert set(data["volumes"]) == {"postgres_data", "backups_data"}
