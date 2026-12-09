"""Pydantic v2 validation schemas for Passive Skill Tree static configs."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, model_validator

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

PositiveInt = Annotated[int, Field(gt=0)]
UnitProbability = Annotated[FiniteNumber, Field(ge=0.0, le=1.0)]
MixtureMultiplier = Annotated[FiniteNumber, Field(ge=0.0, le=2.0)]
SocketCount = Annotated[int, Field(ge=0, le=4)]

EQUIPMENT_SOCKET_KEYS: tuple[str, ...] = (
    "Default Helmets Sockets",
    "Default Chestplates Sockets",
    "Default Leggings Sockets",
    "Default Boots Sockets",
    "Default Weapons Sockets",
    "Default Shields Sockets",
    "Default Rings Sockets",
    "Default Necklaces Sockets",
)


class _BaseSkillPointsSection(StrictModConfigModel):
    """Shared `["Skill Points"]` fields for common and server Passive Skill Tree configs."""

    first_skill_point_cost: PositiveInt = Field(alias="First skill point cost")
    last_skill_point_cost: PositiveInt = Field(alias="Last skill point cost")
    use_skill_points_costs_array: bool = Field(alias="Use skill points costs array")
    levelup_costs: list[PositiveInt] = Field(alias="Levelup costs")
    show_chat_messages: bool = Field(alias="Show chat messages")
    enable_experience_exchange: bool = Field(
        alias="Enable exprerience exchange for skill points"
    )


class CommonSkillPointsSection(_BaseSkillPointsSection):
    """`["Skill Points"]` table in `skilltree-common.toml` (`Maximum skill points` in 1..1000)."""

    maximum_skill_points: int = Field(ge=1, le=1000, alias="Maximum skill points")

    @model_validator(mode="after")
    def _validate_levelup_costs_length(self) -> CommonSkillPointsSection:
        if len(self.levelup_costs) != self.maximum_skill_points:
            raise ValueError(
                f'"Levelup costs" length ({len(self.levelup_costs)}) must equal '
                f'"Maximum skill points" ({self.maximum_skill_points}) because Passive '
                "Skill Tree indexes one cost entry per skill point."
            )
        return self


class ServerSkillPointsSection(_BaseSkillPointsSection):
    """`["Skill Points"]` table in `skilltree-server.toml` (`Maximum skill points` > 1)."""

    maximum_skill_points: int = Field(gt=1, alias="Maximum skill points")

    @model_validator(mode="after")
    def _validate_levelup_costs_length(self) -> ServerSkillPointsSection:
        if len(self.levelup_costs) != self.maximum_skill_points:
            raise ValueError(
                f'"Levelup costs" length ({len(self.levelup_costs)}) must equal '
                f'"Maximum skill points" ({self.maximum_skill_points}) because Passive '
                "Skill Tree indexes one cost entry per skill point."
            )
        return self


class GemsSection(StrictModConfigModel):
    """`[Gems]` table in `skilltree-common.toml`."""

    base_drop_chance: UnitProbability = Field(alias="Base drop chance")


class EquipmentSection(StrictModConfigModel):
    """`[Equipment]` table in `skilltree-common.toml`."""

    default_helmets_sockets: SocketCount = Field(alias="Default Helmets Sockets")
    default_chestplates_sockets: SocketCount = Field(alias="Default Chestplates Sockets")
    default_leggings_sockets: SocketCount = Field(alias="Default Leggings Sockets")
    default_boots_sockets: SocketCount = Field(alias="Default Boots Sockets")
    default_weapons_sockets: SocketCount = Field(alias="Default Weapons Sockets")
    default_shields_sockets: SocketCount = Field(alias="Default Shields Sockets")
    default_rings_sockets: SocketCount = Field(alias="Default Rings Sockets")
    default_necklaces_sockets: SocketCount = Field(alias="Default Necklaces Sockets")
    blacklisted_items: list[NonEmptyStr] = Field(
        alias="IDs of items that shouldn't have sockets"
    )


class AmnesiaScrollSection(StrictModConfigModel):
    """`["Amnesia Scroll"]` table shared by common and server TOML files."""

    amnesia_scroll_penalty: UnitProbability = Field(alias="Amnesia scroll penalty")
    drop_from_ender_dragon: bool = Field(
        alias="Drop amnesia scrolls from the Ender Dragon"
    )


class ExperienceSection(StrictModConfigModel):
    """`[Experience]` table shared by common and server TOML files."""

    grindstone_experience_multiplier: UnitProbability = Field(
        alias="Grindstone experience multiplier"
    )


class MixturesSection(StrictModConfigModel):
    """`[Mixtures]` table in `skilltree-common.toml`."""

    effects_duration_multiplier: MixtureMultiplier = Field(
        alias="Effects duration multiplier"
    )
    effects_strength_multiplier: MixtureMultiplier = Field(
        alias="Effects strength multiplier"
    )


class SkillTreeCommonConfig(StrictModConfigModel):
    """Top-level schema for `skilltree-common.toml`."""

    skill_points: CommonSkillPointsSection = Field(alias="Skill Points")
    gems: GemsSection = Field(alias="Gems")
    equipment: EquipmentSection = Field(alias="Equipment")
    amnesia_scroll: AmnesiaScrollSection = Field(alias="Amnesia Scroll")
    experience: ExperienceSection = Field(alias="Experience")
    mixtures: MixturesSection = Field(alias="Mixtures")


class SkillTreeServerConfig(StrictModConfigModel):
    """Top-level schema for `skilltree-server.toml`."""

    skill_points: ServerSkillPointsSection = Field(alias="Skill Points")
    amnesia_scroll: AmnesiaScrollSection = Field(alias="Amnesia Scroll")
    experience: ExperienceSection = Field(alias="Experience")
