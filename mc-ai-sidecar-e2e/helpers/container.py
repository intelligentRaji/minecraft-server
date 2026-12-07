"""Docker container lifecycle harness for mc-ai-sidecar E2E tests."""

from __future__ import annotations

import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

DEFAULT_AUTH_TOKEN = "e2e-sidecar-token"
DEFAULT_CACHE_VOLUME = "mc-ai-sidecar-e2e-cache"
DEFAULT_TEST_PLAYER_UUID = "00000000-0000-0000-0000-000000000001"
DEFAULT_TEST_PLAYER_NAME = "TestPlayer"
DEFAULT_COORDINATES: dict[str, int] = {"x": 120, "y": 64, "z": -340}
_UNSET = object()


def _run_docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=check,
        text=True,
        capture_output=True,
    )


def ensure_e2e_image(image_tag: str, context_dir: str) -> None:
    """Build the mc-ai-sidecar Docker image from the real Dockerfile."""
    result = _run_docker(
        "build",
        "--tag",
        image_tag,
        "--file",
        f"{context_dir}/Dockerfile",
        context_dir,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"docker build failed (exit={result.returncode}):\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )


def _container_logs(container_id: str, *, tail: int = 80) -> str:
    result = _run_docker("logs", "--tail", str(tail), container_id, check=False)
    return (result.stdout + "\n" + result.stderr).strip()


def _resolve_host_port(container_id: str, container_port: str = "8000/tcp") -> str:
    """Resolve the ephemeral host port mapped to container_port with diagnostic logs on failure."""
    port_result = _run_docker("port", container_id, container_port, check=False)
    lines = [line.strip() for line in port_result.stdout.splitlines() if line.strip()]
    if port_result.returncode != 0 or not lines or ":" not in lines[0]:
        raise RuntimeError(
            f"docker port {container_id[:12]} {container_port} failed (exit={port_result.returncode}):\n"
            f"STDOUT: {port_result.stdout.strip()!r}\n"
            f"STDERR: {port_result.stderr.strip()!r}\n"
            f"Container logs:\n{_container_logs(container_id)}"
        )
    return lines[0].rsplit(":", 1)[1]


def build_issue_payload(
    *,
    raw_message: str = "waystone in twilight forest teleports me under the ground and i suffocate",
    player_uuid: str = DEFAULT_TEST_PLAYER_UUID,
    player_name: str = DEFAULT_TEST_PLAYER_NAME,
    category_hint: str | None = "bug",
    coordinates: dict[str, int] | object | None = _UNSET,
) -> dict[str, Any]:
    """Build a synthetic /api/v1/issues request payload."""
    resolved_coords = dict(DEFAULT_COORDINATES) if coordinates is _UNSET else coordinates
    return {
        "player_uuid": player_uuid,
        "player_name": player_name,
        "category_hint": category_hint,
        "raw_message": raw_message,
        "context": {
            "dimension": "twilightforest:twilight_forest",
            "biome": "twilightforest:firefly_forest",
            "held_item": "waystones:warp_stone",
            "health": 14.0,
            "game_mode": "survival",
            "coordinates": resolved_coords,
            "server_version": "Minecraft 1.20.1 / Forge 47.4.28",
        },
    }


@dataclass
class SidecarContainer:
    """Running mc-ai-sidecar Docker container with isolated SQLite volume and HTTP client helpers."""

    container_id: str
    data_volume: str
    base_url: str
    auth_token: str

    def auth_headers(self, token: str | None = None) -> dict[str, str]:
        resolved = self.auth_token if token is None else token
        return {"X-Sidecar-Token": resolved}

    def logs(self, *, tail: int = 80) -> str:
        return _container_logs(self.container_id, tail=tail)

    def exec_output(self, *cmd: str) -> str:
        """Execute a diagnostic command inside the running container and return stripped stdout."""
        result = _run_docker("exec", self.container_id, *cmd, check=False)
        if result.returncode != 0:
            raise RuntimeError(
                f"docker exec {self.container_id[:12]} {cmd!r} failed (exit={result.returncode}):\n"
                f"STDOUT: {result.stdout.strip()!r}\n"
                f"STDERR: {result.stderr.strip()!r}\n"
                f"Container logs:\n{self.logs()}"
            )
        return result.stdout.strip()

    def is_running(self) -> bool:
        result = _run_docker("inspect", "-f", "{{.State.Running}}", self.container_id, check=False)
        return result.returncode == 0 and result.stdout.strip() == "true"

    def wait_healthy(self, *, timeout_seconds: float = 90.0) -> dict[str, Any]:
        """Poll GET /health until HTTP 200 or fail fast with container logs."""
        deadline = time.monotonic() + timeout_seconds
        last_error: str = "no response yet"
        with httpx.Client(base_url=self.base_url, timeout=5.0, trust_env=False) as client:
            while time.monotonic() < deadline:
                if not self.is_running():
                    raise RuntimeError(
                        f"Container {self.container_id[:12]} exited before becoming healthy.\n"
                        f"Container logs:\n{self.logs()}"
                    )
                try:
                    resp = client.get("/health")
                    if resp.status_code == 200:
                        payload: dict[str, Any] = resp.json()
                        return payload
                    last_error = f"HTTP {resp.status_code}: {resp.text}"
                except httpx.HTTPError as err:
                    last_error = str(err)
                time.sleep(0.25)

        raise TimeoutError(
            f"Container {self.container_id[:12]} did not become healthy within {timeout_seconds:.1f}s "
            f"(last error: {last_error}).\nContainer logs:\n{self.logs()}"
        )

    def restart(self, *, timeout_seconds: float = 60.0) -> dict[str, Any]:
        """Restart the container preserving its /app/data volume and wait until healthy."""
        restarted = _run_docker("restart", self.container_id, check=False)
        if restarted.returncode != 0:
            raise RuntimeError(
                f"docker restart {self.container_id[:12]} failed (exit={restarted.returncode}):\n"
                f"STDOUT: {restarted.stdout.strip()!r}\n"
                f"STDERR: {restarted.stderr.strip()!r}\n"
                f"Container logs:\n{self.logs()}"
            )
        host_port = _resolve_host_port(self.container_id)
        self.base_url = f"http://127.0.0.1:{host_port}"
        return self.wait_healthy(timeout_seconds=timeout_seconds)

    def get(self, path: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        with httpx.Client(base_url=self.base_url, timeout=30.0, trust_env=False) as client:
            return client.get(path, headers=headers)

    def post(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        with httpx.Client(base_url=self.base_url, timeout=30.0, trust_env=False) as client:
            return client.post(path, json=json_body, headers=headers)

    def post_issue(
        self,
        *,
        raw_message: str = "waystone in twilight forest teleports me under the ground and i suffocate",
        player_uuid: str = DEFAULT_TEST_PLAYER_UUID,
        player_name: str = DEFAULT_TEST_PLAYER_NAME,
        category_hint: str | None = "bug",
        coordinates: dict[str, int] | object | None = _UNSET,
    ) -> httpx.Response:
        return self.post(
            "/api/v1/issues",
            json_body=build_issue_payload(
                raw_message=raw_message,
                player_uuid=player_uuid,
                player_name=player_name,
                category_hint=category_hint,
                coordinates=coordinates,
            ),
            headers=self.auth_headers(),
        )

    def close(self) -> None:
        try:
            _run_docker("rm", "-f", self.container_id, check=False)
        finally:
            _run_docker("volume", "rm", "-f", self.data_volume, check=False)


def start_sidecar_container(
    *,
    image: str,
    github_base_url: str,
    gemini_base_url: str,
    github_app_id: str = "123456",
    github_app_installation_id: str = "987654",
    github_app_private_key_host_path: Path | None = None,
    cache_volume: str = DEFAULT_CACHE_VOLUME,
    env_overrides: dict[str, str] | None = None,
    ready_timeout_seconds: float = 90.0,
) -> SidecarContainer:
    """Start an isolated mc-ai-sidecar container with acquire-and-guard cleanup on startup failure."""
    suffix = uuid.uuid4().hex[:10]
    container_name = f"mc-ai-sidecar-e2e-{suffix}"
    data_volume = f"mc-ai-sidecar-e2e-data-{suffix}"

    env: dict[str, str] = {
        "AI_SIDECAR_TOKEN": DEFAULT_AUTH_TOKEN,
        "GITHUB_APP_ID": github_app_id,
        "GITHUB_APP_INSTALLATION_ID": github_app_installation_id,
        "GITHUB_APP_PRIVATE_KEY_PATH": "/run/secrets/github-app.pem",
        "GITHUB_REPO": "test-org/test-repo",
        "GITHUB_API_BASE_URL": github_base_url,
        "GEMINI_API_KEY": "e2e-fake-gemini-key",
        "GEMINI_MODEL": "gemini-3.5-flash-lite",
        "GOOGLE_GEMINI_BASE_URL": gemini_base_url,
        "ISSUE_COOLDOWN_SECONDS": "0",
        "ISSUE_DAILY_LIMIT": "5",
        "ISSUE_DAILY_REQUEST_LIMIT": "10",
        "ISSUE_GLOBAL_HOURLY_LIMIT": "20",
        "ISSUE_GLOBAL_HOURLY_REQUEST_LIMIT": "30",
        "ISSUE_GLOBAL_DAILY_REQUEST_LIMIT": "100",
        "ISSUE_INCLUDE_COORDS": "false",
        "ISSUE_COMMENT_ON_DUPLICATE": "true",
        "ISSUE_MAX_DUPLICATE_COMMENTS_PER_ISSUE": "5",
        "ISSUE_REPEAT_CACHE_TTL_SECONDS": "0",
        "ISSUE_FAST_DUPLICATE_MAX_DISTANCE": "0.0",
        "ISSUE_SYNC_INTERVAL_MINUTES": "60",
        "ISSUE_ENABLE_BACKGROUND_SYNC": "true",
    }
    if env_overrides:
        env.update(env_overrides)

    cmd: list[str] = [
        "run",
        "-d",
        "--name",
        container_name,
        "--add-host=host.docker.internal:host-gateway",
        "-p",
        "127.0.0.1::8000",
        "-v",
        f"{data_volume}:/app/data",
        "-v",
        f"{cache_volume}:/app/cache",
    ]
    if github_app_private_key_host_path is not None:
        cmd.extend(["-v", f"{github_app_private_key_host_path}:/run/secrets/github-app.pem:ro"])
    for key, value in sorted(env.items()):
        cmd.extend(["-e", f"{key}={value}"])
    cmd.append(image)

    started = _run_docker(*cmd, check=False)
    if started.returncode != 0:
        try:
            _run_docker("rm", "-f", container_name, check=False)
        finally:
            _run_docker("volume", "rm", "-f", data_volume, check=False)
        raise RuntimeError(f"docker run failed (exit={started.returncode}):\n{started.stderr}")

    container_id = started.stdout.strip()
    try:
        host_port = _resolve_host_port(container_id)
        container = SidecarContainer(
            container_id=container_id,
            data_volume=data_volume,
            base_url=f"http://127.0.0.1:{host_port}",
            auth_token=env["AI_SIDECAR_TOKEN"],
        )
        container.wait_healthy(timeout_seconds=ready_timeout_seconds)
        return container
    except BaseException:
        try:
            _run_docker("rm", "-f", container_id, check=False)
        finally:
            _run_docker("volume", "rm", "-f", data_volume, check=False)
        raise


type SidecarFactory = Callable[..., SidecarContainer]
