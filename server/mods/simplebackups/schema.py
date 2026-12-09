"""Pydantic v2 validation schemas for Simple Backups TOML configs."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator

from _bridge import NonEmptyStr, StrictModConfigModel

COMMON_REL_PATH = "simplebackups-common.toml"
SERVER_REL_PATH = "simplebackups-server.toml"

BackupType = Literal["FULL_BACKUPS", "MODIFIED_SINCE_LAST", "MODIFIED_SINCE_FULL"]
MAX_DISK_SIZE_RE = re.compile(r"^\d+\s+(B|KB|MB|GB|TB)$")


class ErrorHandlingSection(StrictModConfigModel):
    """`[error_handling]` table in `simplebackups-common.toml`."""

    collectErrors: bool
    deleteUnfinishedBackup: bool


class ToIgnoreSection(StrictModConfigModel):
    """`[to_ignore]` table in `simplebackups-common.toml`."""

    ignored_paths: list[NonEmptyStr]
    ignored_files: list[NonEmptyStr]
    ignored_files_regex: str


class ModCompatSection(StrictModConfigModel):
    """`[mod_compat]` table in `simplebackups-common.toml`."""

    mc2discord: bool
    onlyFavorites: bool


class SimpleBackupsCommonConfig(StrictModConfigModel):
    """Top-level schema for `simplebackups-common.toml`."""

    enabled: bool
    backupType: BackupType
    saveAll: bool
    fullBackupTimer: int = Field(ge=1, le=5259600)
    backupsToKeep: int = Field(ge=1, le=32767)
    timer: int = Field(ge=1, le=32767)
    compressionLevel: int = Field(ge=-1, le=9)
    sendMessages: bool
    maxDiskSize: str
    outputPath: str
    noPlayerBackups: bool
    createSubDirs: bool
    useTickCounter: bool
    error_handling: ErrorHandlingSection
    to_ignore: ToIgnoreSection
    mod_compat: ModCompatSection

    @field_validator("outputPath")
    @classmethod
    def _validate_output_path(cls, value: str) -> str:
        if value != "simplebackups":
            raise ValueError(
                f'outputPath must be "simplebackups" (got {value!r}) as a relative path '
                "inside data/ with no '..' or leading '/', ensuring backup archives stay "
                "inside data/simplebackups/ and never escape the server data volume."
            )
        return value

    @field_validator("maxDiskSize")
    @classmethod
    def _validate_max_disk_size(cls, value: str) -> str:
        if not MAX_DISK_SIZE_RE.match(value):
            raise ValueError(
                f"maxDiskSize must match '<number> <B|KB|MB|GB|TB>' (got {value!r}) "
                "so Forge/Simple Backups can parse the storage quota and prune old archives."
            )
        return value


class SimpleBackupsServerConfig(StrictModConfigModel):
    """Top-level schema for `simplebackups-server.toml`."""

    commandsCheatsDisabled: bool
    messagesForEveryone: bool

    @field_validator("commandsCheatsDisabled")
    @classmethod
    def _validate_commands_cheats_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(
                f"commandsCheatsDisabled must be false (got {value!r}) because on a "
                "multiplayer server setting it to true allows non-OP players without "
                "cheats or permissions to trigger /simplebackups commands."
            )
        return value
