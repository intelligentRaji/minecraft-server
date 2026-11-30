"""Schema validation, parsing, serialization, and diffing for modpack.lock.json."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

LOCK_SCHEMA_VERSION = 1
DEFAULT_LOCK_FILENAME = "modpack.lock.json"
ALL_CATEGORIES: tuple[str, ...] = ("server-client", "server-only", "client-only")
SERVER_CATEGORIES: frozenset[str] = frozenset({"server-client", "server-only"})
SAFE_JAR_NAME_RE = re.compile(r"^[A-Za-z0-9._+-]+\.jar$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
GDRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,128}$")
VALID_SOURCES: frozenset[str] = frozenset({"modrinth", "gdrive"})


@dataclass(frozen=True)
class LockedMod:
    """Single pinned mod binary entry in modpack.lock.json."""

    category: str
    filename: str
    sha256: str
    size: int
    source: str
    url: str = ""
    file_id: str = ""
    project_id: str = ""
    version_id: str = ""

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "category": self.category,
            "filename": self.filename,
            "sha256": self.sha256,
            "size": self.size,
            "source": self.source,
        }
        if self.url:
            payload["url"] = self.url
        if self.file_id:
            payload["file_id"] = self.file_id
        if self.project_id:
            payload["project_id"] = self.project_id
        if self.version_id:
            payload["version_id"] = self.version_id
        return payload


@dataclass(frozen=True)
class ModpackLock:
    """Validated snapshot of all locked mods across categories."""

    schema_version: int
    mods: tuple[LockedMod, ...]

    def mods_for_categories(self, categories: tuple[str, ...] = ALL_CATEGORIES) -> tuple[LockedMod, ...]:
        category_set = set(categories)
        return tuple(mod for mod in self.mods if mod.category in category_set)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "mods": [mod.to_dict() for mod in self.mods],
        }


def _validate_https_url(raw_url: object, context: str) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError(f"{context}: 'url' must be a non-empty https:// URL")
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"{context}: 'url' must use https:// scheme with valid host, got {url!r}")
    return url


def _validate_mod_entry(raw_entry: object, index: int) -> LockedMod:
    context = f"mods[{index}]"
    if not isinstance(raw_entry, dict):
        raise ValueError(f"{context}: expected JSON object")

    category = raw_entry.get("category")
    if not isinstance(category, str) or category not in ALL_CATEGORIES:
        raise ValueError(f"{context}: invalid category {category!r}; expected one of {ALL_CATEGORIES}")

    filename = raw_entry.get("filename")
    if not isinstance(filename, str) or not SAFE_JAR_NAME_RE.fullmatch(filename):
        raise ValueError(f"{context}: unsafe or invalid jar filename {filename!r}")

    sha256_raw = raw_entry.get("sha256")
    if not isinstance(sha256_raw, str) or not SHA256_HEX_RE.fullmatch(sha256_raw.lower()):
        raise ValueError(f"{context} ({filename}): 'sha256' must be a 64-character hex string")
    sha256 = sha256_raw.lower()

    size = raw_entry.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError(f"{context} ({filename}): 'size' must be a non-negative integer")

    source = raw_entry.get("source")
    if not isinstance(source, str) or source not in VALID_SOURCES:
        raise ValueError(f"{context} ({filename}): invalid source {source!r}; expected one of {sorted(VALID_SOURCES)}")

    url = ""
    file_id = ""
    if source == "modrinth":
        url = _validate_https_url(raw_entry.get("url"), f"{context} ({filename})")
    elif source == "gdrive":
        raw_id = raw_entry.get("file_id")
        if not isinstance(raw_id, str) or not GDRIVE_ID_RE.fullmatch(raw_id.strip()):
            raise ValueError(f"{context} ({filename}): invalid Google Drive 'file_id' {raw_id!r}")
        file_id = raw_id.strip()

    project_id_raw = raw_entry.get("project_id", "")
    version_id_raw = raw_entry.get("version_id", "")
    project_id = project_id_raw.strip() if isinstance(project_id_raw, str) else ""
    version_id = version_id_raw.strip() if isinstance(version_id_raw, str) else ""

    return LockedMod(
        category=category,
        filename=filename,
        sha256=sha256,
        size=size,
        source=source,
        url=url,
        file_id=file_id,
        project_id=project_id,
        version_id=version_id,
    )


def validate_lock_data(raw: object) -> ModpackLock:
    """Validate decoded lockfile JSON object and return deterministic sorted ModpackLock."""
    if not isinstance(raw, dict):
        raise ValueError("modpack.lock.json root must be a JSON object")

    version = raw.get("schema_version")
    if isinstance(version, bool) or version != LOCK_SCHEMA_VERSION:
        raise ValueError(f"Unsupported modpack.lock.json schema_version {version!r}; expected {LOCK_SCHEMA_VERSION}")

    raw_mods = raw.get("mods")
    if not isinstance(raw_mods, list):
        raise ValueError("modpack.lock.json must contain a 'mods' list")

    seen_category_names: set[tuple[str, str]] = set()
    seen_server_names: dict[str, str] = {}
    parsed_mods: list[LockedMod] = []

    for idx, item in enumerate(raw_mods):
        entry = _validate_mod_entry(item, idx)
        key = (entry.category, entry.filename)
        if key in seen_category_names:
            raise ValueError(f"Duplicate mod entry for {entry.category}/{entry.filename}")
        seen_category_names.add(key)

        if entry.category in SERVER_CATEGORIES:
            prior = seen_server_names.get(entry.filename)
            if prior is not None:
                raise ValueError(
                    f"Duplicate server mod filename '{entry.filename}' across {prior} and {entry.category}"
                )
            seen_server_names[entry.filename] = entry.category
        parsed_mods.append(entry)

    category_order = {cat: idx for idx, cat in enumerate(ALL_CATEGORIES)}
    parsed_mods.sort(key=lambda m: (category_order[m.category], m.filename.lower(), m.filename))
    return ModpackLock(schema_version=LOCK_SCHEMA_VERSION, mods=tuple(parsed_mods))


def parse_lock_bytes(raw_bytes: bytes) -> ModpackLock:
    """Decode and validate UTF-8 JSON bytes as a ModpackLock."""
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid modpack.lock.json JSON: {exc}") from exc
    return validate_lock_data(parsed)


def load_lockfile(path: Path) -> ModpackLock:
    """Load and validate modpack.lock.json from disk."""
    if not path.is_file():
        raise FileNotFoundError(f"Lockfile not found: {path}")
    return parse_lock_bytes(path.read_bytes())


def dump_lockfile(lock: ModpackLock) -> str:
    """Serialize ModpackLock into canonical formatted JSON with trailing newline."""
    validated = validate_lock_data(lock.to_dict())
    return json.dumps(validated.to_dict(), indent=2) + "\n"


def diff_lock_categories(old_lock: ModpackLock | None, new_lock: ModpackLock) -> set[str]:
    """Return categories whose locked mod filenames, sizes, or sha256 digests differ."""
    old_map: dict[str, dict[str, tuple[str, int]]] = {cat: {} for cat in ALL_CATEGORIES}
    new_map: dict[str, dict[str, tuple[str, int]]] = {cat: {} for cat in ALL_CATEGORIES}

    if old_lock is not None:
        for mod in old_lock.mods:
            old_map[mod.category][mod.filename] = (mod.sha256, mod.size)
    for mod in new_lock.mods:
        new_map[mod.category][mod.filename] = (mod.sha256, mod.size)

    return {cat for cat in ALL_CATEGORIES if old_map[cat] != new_map[cat]}
