"""Tests for the modpack/ vs. modpack.lock.json check (app/lockfile.py) and its API effects."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.lockfile import compare, parse_lockfile
from app.main import create_app
from app.manifest import ModEntry

ADMIN_HEADERS = {"X-Admin-Token": "secret-admin"}
CLIENT_HEADERS = {"Authorization": "Bearer secret-client"}
JARS = {
    ("server-client", "create.jar"): b"create-jar-payload",
    ("server-only", "luckperms.jar"): b"server-only-payload",
    ("client-only", "oculus.jar"): b"oculus-jar-payload",
}


def _lock_entry(category: str, filename: str, payload: bytes) -> dict[str, object]:
    return {
        "category": category,
        "filename": filename,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size": len(payload),
    }


def _write_lockfile(path: Path, jars: dict[tuple[str, str], bytes]) -> Path:
    mods = [_lock_entry(category, filename, payload) for (category, filename), payload in jars.items()]
    path.write_text(json.dumps({"schema_version": 1, "mods": mods}), encoding="utf-8")
    return path


@pytest.fixture()
def lockfile(tmp_path: Path, modpack_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for (category, filename), payload in JARS.items():
        (modpack_dir / category / filename).write_bytes(payload)
    path = _write_lockfile(tmp_path / "modpack.lock.json", JARS)
    monkeypatch.setenv("MODPACK_DIR", str(modpack_dir))
    monkeypatch.setenv("MODSYNC_ADMIN_TOKEN", "secret-admin")
    monkeypatch.setenv("MODSYNC_CLIENT_TOKEN", "secret-client")
    monkeypatch.setenv("MODSYNC_LOCKFILE", str(path))
    return path


def _client(monkeypatch: pytest.MonkeyPatch, mode: str) -> Iterator[TestClient]:
    monkeypatch.setenv("MODSYNC_LOCKFILE_CHECK", mode)
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def strict_client(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    yield from _client(monkeypatch, "strict")


@pytest.fixture()
def warn_client(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    yield from _client(monkeypatch, "warn")


def _entry(category: str, filename: str, payload: bytes) -> ModEntry:
    return ModEntry(
        filename=filename,
        category=category,
        sha256=hashlib.sha256(payload).hexdigest(),
        size=len(payload),
        url="",
    )


def test_compare_reports_missing_extra_and_changed() -> None:
    locked = parse_lockfile(
        json.dumps(
            {
                "schema_version": 1,
                "mods": [
                    _lock_entry("server-client", "create.jar", b"a"),
                    _lock_entry("server-only", "gone.jar", b"b"),
                ],
            }
        ).encode()
    )
    present = [_entry("server-client", "create.jar", b"edited"), _entry("client-only", "new.jar", b"c")]

    report = compare("strict", locked, present)

    assert report.missing == ("server-only/gone.jar",)
    assert report.extra == ("client-only/new.jar",)
    assert report.changed == ("server-client/create.jar",)
    assert report.blocking
    assert report.summary() == (
        "modpack differs from the lockfile: 1 missing (server-only/gone.jar); "
        "1 extra (client-only/new.jar); 1 changed (server-client/create.jar)"
    )


def test_compare_in_warn_mode_never_blocks() -> None:
    report = compare("warn", {}, [_entry("client-only", "new.jar", b"c")])

    assert not report.matches
    assert not report.blocking


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"not json", "invalid JSON"),
        (b'{"schema_version": 2, "mods": []}', "schema_version 1"),
        (b'{"schema_version": 1, "mods": [{"category": "nope"}]}', "unknown category"),
        (
            b'{"schema_version": 1, "mods": [{"category": "client-only", "filename": "../x.jar"}]}',
            "invalid filename",
        ),
    ],
)
def test_parse_lockfile_rejects_invalid_input(raw: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_lockfile(raw)


def test_strict_matching_modpack_is_healthy_and_served(strict_client: TestClient) -> None:
    health = strict_client.get("/health")

    assert health.status_code == status.HTTP_200_OK
    assert health.json()["lockfile"]["matches"] is True
    assert strict_client.get("/api/manifest", headers=CLIENT_HEADERS).status_code == status.HTTP_200_OK


def test_strict_mismatch_fails_health_and_blocks_mods(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_lockfile(lockfile, {key: value for key, value in JARS.items() if key[0] != "client-only"})

    for client in _client(monkeypatch, "strict"):
        health = client.get("/health")
        assert health.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert health.json()["lockfile"]["extra"] == ["client-only/oculus.jar"]

        blocked = [
            client.get("/api/manifest", headers=CLIENT_HEADERS),
            client.get("/api/mods/server-client/create.jar", headers=CLIENT_HEADERS),
            client.get("/api/admin/server-manifest", headers=ADMIN_HEADERS),
            client.get("/api/admin/mods/server-only/luckperms.jar", headers=ADMIN_HEADERS),
        ]
        assert [resp.status_code for resp in blocked] == [status.HTTP_503_SERVICE_UNAVAILABLE] * 4
        assert "1 extra (client-only/oculus.jar)" in blocked[0].json()["detail"]


def test_strict_reload_recovers_after_modpack_is_fixed(strict_client: TestClient, modpack_dir: Path) -> None:
    (modpack_dir / "client-only" / "extra.jar").write_bytes(b"unlocked")

    conflict = strict_client.post("/api/reload", headers=ADMIN_HEADERS)
    assert conflict.status_code == status.HTTP_409_CONFLICT
    assert conflict.json()["lockfile"]["extra"] == ["client-only/extra.jar"]
    assert strict_client.get("/health").status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    (modpack_dir / "client-only" / "extra.jar").unlink()

    assert strict_client.post("/api/reload", headers=ADMIN_HEADERS).status_code == status.HTTP_200_OK
    assert strict_client.get("/health").status_code == status.HTTP_200_OK


def test_strict_health_recovers_without_reload_once_modpack_matches(
    lockfile: Path, modpack_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    extra = modpack_dir / "client-only" / "extra.jar"
    extra.write_bytes(b"unlocked")

    for client in _client(monkeypatch, "strict"):
        assert client.get("/health").status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        extra.unlink()
        assert client.get("/health").status_code == status.HTTP_200_OK
        assert client.get("/api/manifest", headers=CLIENT_HEADERS).status_code == status.HTTP_200_OK


def test_strict_missing_lockfile_blocks(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lockfile.unlink()

    for client in _client(monkeypatch, "strict"):
        health = client.get("/health")
        assert health.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "not found" in health.json()["lockfile"]["summary"]


def test_warn_mismatch_stays_healthy_and_reports_difference(
    warn_client: TestClient, modpack_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (modpack_dir / "server-client" / "create.jar").write_bytes(b"edited locally")

    reload = warn_client.post("/api/reload", headers=ADMIN_HEADERS)

    assert reload.status_code == status.HTTP_200_OK
    assert reload.json()["lockfile"]["changed"] == ["server-client/create.jar"]
    assert warn_client.get("/health").status_code == status.HTTP_200_OK
    assert warn_client.get("/api/manifest", headers=CLIENT_HEADERS).status_code == status.HTTP_200_OK
    assert "1 changed (server-client/create.jar)" in caplog.text


def test_off_skips_the_check_even_without_lockfile(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lockfile.unlink()

    for client in _client(monkeypatch, "off"):
        health = client.get("/health")
        assert health.status_code == status.HTTP_200_OK
        assert health.json()["lockfile"]["summary"] == "lockfile check is off"


def test_invalid_mode_is_rejected(lockfile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODSYNC_LOCKFILE_CHECK", "loose")

    with pytest.raises(ValueError, match="MODSYNC_LOCKFILE_CHECK must be one of strict, warn, off"):
        create_app()
