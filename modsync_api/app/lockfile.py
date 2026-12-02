"""Compare the served modpack/ with the modpack.lock.json baked into the image.

Modes (MODSYNC_LOCKFILE_CHECK):
- ``strict``: any difference, or a missing/invalid lockfile, makes /health return 503 and blocks
  manifest and mod downloads until the modpack is fixed and `/api/reload` passes.
- ``warn``: differences are logged and reported, but everything is served.
- ``off``: no check.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from .manifest import ALL_CATEGORIES, SAFE_JAR_NAME_RE, ManifestStore, ModEntry

LockfileMode = Literal["strict", "warn", "off"]
LOCKFILE_MODES: tuple[LockfileMode, ...] = get_args(LockfileMode)
LOCK_SCHEMA_VERSION = 1
SUMMARY_NAME_LIMIT = 5

# uvicorn configures this logger, so its records reach the container log.
logger = logging.getLogger("uvicorn.error")

LockedJars = Mapping[tuple[str, str], tuple[str, int]]


def parse_lockfile(raw: bytes) -> dict[tuple[str, str], tuple[str, int]]:
    """Parse modpack.lock.json into {(category, filename): (sha256, size)}; raise ValueError if invalid."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != LOCK_SCHEMA_VERSION:
        raise ValueError(f"expected a JSON object with schema_version {LOCK_SCHEMA_VERSION}")
    mods = data.get("mods")
    if not isinstance(mods, list):
        raise ValueError("'mods' must be a list")

    locked: dict[tuple[str, str], tuple[str, int]] = {}
    for index, item in enumerate(mods):
        if not isinstance(item, dict):
            raise ValueError(f"mods[{index}] must be an object")
        category, filename, sha256, size = (item.get(key) for key in ("category", "filename", "sha256", "size"))
        if category not in ALL_CATEGORIES:
            raise ValueError(f"mods[{index}]: unknown category {category!r}")
        if not isinstance(filename, str) or not SAFE_JAR_NAME_RE.fullmatch(filename):
            raise ValueError(f"mods[{index}]: invalid filename {filename!r}")
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise ValueError(f"mods[{index}] ({filename}): invalid sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError(f"mods[{index}] ({filename}): invalid size")
        locked[(category, filename)] = (sha256.lower(), size)
    return locked


@dataclass(frozen=True)
class LockfileReport:
    """Result of one comparison; names are `category/filename`."""

    mode: LockfileMode
    error: str = ""
    missing: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    checked: bool = True

    @property
    def matches(self) -> bool:
        return self.checked and not self.error and not (self.missing or self.extra or self.changed)

    @property
    def blocking(self) -> bool:
        return self.mode == "strict" and not self.matches

    def summary(self) -> str:
        if not self.checked:
            return "lockfile check is off"
        if self.error:
            return f"lockfile unusable: {self.error}"
        if self.matches:
            return "modpack matches the lockfile"
        parts = [
            f"{len(names)} {label} ({_preview(names)})"
            for label, names in (("missing", self.missing), ("extra", self.extra), ("changed", self.changed))
            if names
        ]
        return "modpack differs from the lockfile: " + "; ".join(parts)

    def to_dict(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "matches": self.matches,
            "summary": self.summary(),
            "missing": list(self.missing),
            "extra": list(self.extra),
            "changed": list(self.changed),
        }


def _preview(names: tuple[str, ...]) -> str:
    shown = ", ".join(names[:SUMMARY_NAME_LIMIT])
    hidden = len(names) - SUMMARY_NAME_LIMIT
    return f"{shown}, +{hidden} more" if hidden > 0 else shown


def compare(mode: LockfileMode, locked: LockedJars, present: Iterable[ModEntry]) -> LockfileReport:
    """Diff the jars present in modpack/ against the locked set."""
    actual = {(mod.category, mod.filename): (mod.sha256, mod.size) for mod in present}
    return LockfileReport(
        mode=mode,
        missing=_names(locked.keys() - actual.keys()),
        extra=_names(actual.keys() - locked.keys()),
        changed=_names(key for key in locked.keys() & actual.keys() if locked[key] != actual[key]),
    )


def _names(keys: Iterable[tuple[str, str]]) -> tuple[str, ...]:
    return tuple(f"{category}/{filename}" for category, filename in sorted(keys))


class LockfileGuard:
    """Runs the check on startup and reload, and remembers the last result for request handlers."""

    def __init__(self, mode: LockfileMode, lockfile_path: Path) -> None:
        self.mode: LockfileMode = mode
        self.lockfile_path = lockfile_path
        self._lock = threading.Lock()
        self._report = LockfileReport(mode=mode, checked=mode != "off")

    @property
    def report(self) -> LockfileReport:
        with self._lock:
            return self._report

    def check(self, store: ManifestStore) -> LockfileReport:
        """Re-scan modpack/, compare it with the lockfile, log the outcome, and store the result."""
        if self.mode == "off":
            report = LockfileReport(mode=self.mode, checked=False)
        else:
            report = self._evaluate(store)
            self._log(report)
        with self._lock:
            self._report = report
        return report

    def _evaluate(self, store: ManifestStore) -> LockfileReport:
        try:
            locked = parse_lockfile(self.lockfile_path.read_bytes())
        except FileNotFoundError:
            return LockfileReport(mode=self.mode, error=f"{self.lockfile_path} not found")
        except (OSError, ValueError) as exc:
            return LockfileReport(mode=self.mode, error=f"{self.lockfile_path}: {exc}")
        return compare(self.mode, locked, store.scan_all())

    @staticmethod
    def _log(report: LockfileReport) -> None:
        if report.matches:
            logger.info("Lockfile check (%s): %s", report.mode, report.summary())
        elif report.blocking:
            logger.error("Lockfile check (strict): %s. Mods are not served until it matches.", report.summary())
        else:
            logger.warning("Lockfile check (warn): %s", report.summary())
