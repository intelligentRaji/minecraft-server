"""Pydantic v2 validation schemas for Paradigm Essentials config files."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field, field_validator, model_validator

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

COOLDOWNS_STATIC_KEYS: tuple[str, ...] = (
    "commandCooldownSeconds",
    "commandWarmupSeconds",
)

HOLOGRAMS_STATIC_KEYS: tuple[str, ...] = (
    "enabled",
    "defaultViewDistance",
    "defaultRefreshIntervalSeconds",
    "renderMode",
)

NonNegativeInt = Annotated[int, Field(ge=0)]


class DescribedSetting[T](StrictModConfigModel):
    """Paradigm `{description, value}` JSON config entry."""

    description: str
    value: T


class ParadigmMainConfig(StrictModConfigModel):
    """Schema for `mods/paradigm/configs/main.json`."""

    announcementsEnable: DescribedSetting[bool]
    motdEnable: DescribedSetting[bool]
    mentionsEnable: DescribedSetting[bool]
    restartEnable: DescribedSetting[bool]
    debugEnable: DescribedSetting[bool]
    defaultLanguage: DescribedSetting[NonEmptyStr]
    commandManagerEnable: DescribedSetting[bool]
    forceCommandPriorityEnable: DescribedSetting[bool]
    internalPermissionsEnable: DescribedSetting[bool]
    externalCommandPermissionsEnable: DescribedSetting[bool]
    externalCommandPermissionMode: DescribedSetting[NonEmptyStr]
    registerForgePermissionHandler: DescribedSetting[bool]
    telemetryEnable: DescribedSetting[bool]
    updateChatNotificationsEnable: DescribedSetting[bool]
    telemetryIntervalSeconds: DescribedSetting[Annotated[int, Field(ge=1)]]
    telemetryServerId: DescribedSetting[str]
    spawnWorld: DescribedSetting[str]
    spawnX: DescribedSetting[FiniteNumber]
    spawnY: DescribedSetting[FiniteNumber]
    spawnZ: DescribedSetting[FiniteNumber]
    spawnYaw: DescribedSetting[FiniteNumber]
    spawnPitch: DescribedSetting[FiniteNumber]
    homeCommandsEnable: DescribedSetting[bool]
    tpaCommandsEnable: DescribedSetting[bool]
    warpCommandsEnable: DescribedSetting[bool]
    spawnCommandsEnable: DescribedSetting[bool]
    seenCommandEnable: DescribedSetting[bool]
    playtimeEnable: DescribedSetting[bool]
    playtimeFlushIntervalSeconds: DescribedSetting[Annotated[int, Field(ge=1)]]
    ignoreCommandsEnable: DescribedSetting[bool]
    gamemodeCommandsEnable: DescribedSetting[bool]
    flyCommandEnable: DescribedSetting[bool]
    clearInventoryCommandEnable: DescribedSetting[bool]
    timeWeatherCommandsEnable: DescribedSetting[bool]
    speedCommandEnable: DescribedSetting[bool]
    feedCommandEnable: DescribedSetting[bool]
    tpCommandEnable: DescribedSetting[bool]
    healCommandEnable: DescribedSetting[bool]
    moderationCommandsEnable: DescribedSetting[bool]
    adminUtilityCommandsEnable: DescribedSetting[bool]
    rtpCommandsEnable: DescribedSetting[bool]
    rtpMinRadius: DescribedSetting[NonNegativeInt]
    rtpMaxRadius: DescribedSetting[Annotated[int, Field(ge=1)]]
    rtpMaxAttempts: DescribedSetting[Annotated[int, Field(ge=1)]]

    @field_validator("internalPermissionsEnable")
    @classmethod
    def _validate_internal_permissions_disabled(
        cls, entry: DescribedSetting[bool]
    ) -> DescribedSetting[bool]:
        if entry.value is not False:
            raise ValueError(
                f"internalPermissionsEnable.value must be false (got {entry.value!r}) "
                "because LuckPerms is the single source of truth for permissions and "
                "{prefix}/{suffix} metadata rather than Paradigm's internal SQLite "
                "database (paradigm.db)."
            )
        return entry


class ParadigmChatConfig(StrictModConfigModel):
    """Schema for `mods/paradigm/configs/chat.json`."""

    enableStaffChat: DescribedSetting[bool]
    staffChatFormat: DescribedSetting[str]
    enableStaffBossBar: DescribedSetting[bool]
    enablePrivateMessages: DescribedSetting[bool]
    privateMessageToFormat: DescribedSetting[str]
    privateMessageFromFormat: DescribedSetting[str]
    enableGroupChat: DescribedSetting[bool]
    enableJoinLeaveMessages: DescribedSetting[bool]
    joinMessageFormat: DescribedSetting[str]
    leaveMessageFormat: DescribedSetting[str]
    enableFirstJoinMessage: DescribedSetting[bool]
    firstJoinMessageFormat: DescribedSetting[str]
    enableCustomChatFormat: DescribedSetting[bool]
    customChatFormat: DescribedSetting[str]
    enablePlayerNameHover: DescribedSetting[bool]
    playerNameFormat: DescribedSetting[str]
    playerNameHover: DescribedSetting[list[str]]
    playerNameHoverVariants: DescribedSetting[list[dict[str, Any]]]
    playerNameClickAction: DescribedSetting[str]
    playerNameClickValue: DescribedSetting[str]

    @field_validator("customChatFormat")
    @classmethod
    def _validate_chat_format_placeholders(
        cls, entry: DescribedSetting[str]
    ) -> DescribedSetting[str]:
        if "{prefix}{player_name}{suffix}" not in entry.value:
            raise ValueError(
                "customChatFormat.value must contain '{prefix}{player_name}{suffix}' "
                "so LuckPerms staff prefixes (&c&l[OWN] , &c[ADM] , &d[MOD] ) and "
                "FCM Clan suffixes color the prefix, player nickname, and clan tag uniformly."
            )
        return entry


class ParadigmTablistConfig(StrictModConfigModel):
    """Schema for `mods/paradigm/configs/tablist.json`."""

    enabled: DescribedSetting[bool]
    header: DescribedSetting[list[str]]
    footer: DescribedSetting[list[str]]
    playerFormat: DescribedSetting[str]
    sorting: DescribedSetting[list[NonEmptyStr]]
    showPing: DescribedSetting[bool]
    refreshInterval: DescribedSetting[Annotated[int, Field(ge=1)]]
    perWorldOverrides: dict[str, Any]

    @field_validator("playerFormat")
    @classmethod
    def _validate_tablist_format_placeholders(
        cls, entry: DescribedSetting[str]
    ) -> DescribedSetting[str]:
        if "{prefix}{player_name}{suffix}" not in entry.value:
            raise ValueError(
                "playerFormat.value must contain '{prefix}{player_name}{suffix}' "
                "so LuckPerms staff prefixes and FCM Clan suffixes render uniformly "
                "in the player tablist."
            )
        return entry


class ParadigmCooldownsStaticConfig(StrictModConfigModel):
    """Static-only schema for `mods/paradigm/configs/cooldowns.json` (Tier 2 mixed file)."""

    commandCooldownSeconds: dict[NonEmptyStr, NonNegativeInt]
    commandWarmupSeconds: dict[NonEmptyStr, NonNegativeInt]

    @model_validator(mode="before")
    @classmethod
    def _forbid_runtime_cooldowns_key(cls, data: object) -> object:
        if isinstance(data, dict) and "cooldowns" in data:
            raise ValueError(
                "cooldowns.json state isolation violation: runtime key 'cooldowns' must not "
                "exist in repo configs/ because per-player cooldown UUID timestamps are live "
                "server runtime state in data/ that sync.py preserves via key-level merge."
            )
        return data


class ParadigmHologramsStaticConfig(StrictModConfigModel):
    """Static-only schema for `mods/paradigm/configs/holograms.json` (Tier 2 mixed file)."""

    enabled: bool
    defaultViewDistance: Annotated[FiniteNumber, Field(gt=0.0)]
    defaultRefreshIntervalSeconds: Annotated[int, Field(ge=1)]
    renderMode: NonEmptyStr

    @model_validator(mode="before")
    @classmethod
    def _forbid_runtime_holograms_key(cls, data: object) -> object:
        if isinstance(data, dict) and "holograms" in data:
            raise ValueError(
                "holograms.json state isolation violation: runtime key 'holograms' must not "
                "exist in repo configs/ because placed in-world holograms are mutated live "
                "in-game via /hologram and preserved in data/ via key-level merge."
            )
        return data
