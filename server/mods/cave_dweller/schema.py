"""Pydantic v2 schema for Better Cave Dweller `cave_dweller-server.toml`.

Server customizations (so the creature is rare, about one spawn per
5 hours underground, but deadly) are pinned with `custom_value`:
any other value is rejected. To change one, update it both here and in the TOML.
Other fields only have to stay within the mod's own range.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import ResourceLocation, StrictModConfigModel, custom_value

TARGET_REL_PATH = "serverconfig/cave_dweller-server.toml"


class SpawnTimers(StrictModConfigModel):
    can_spawn_min: Annotated[int, custom_value(60, 300, "Rarity comes from spawn_chance_per_tick.")]
    can_spawn_max: Annotated[int, custom_value(60, 600, "Rarity comes from spawn_chance_per_tick.")]
    can_spawn_cooldown_chance: Annotated[
        float, custom_value(0.0, 0.4, "A cooldown replaces the normal timer, which is not wanted.")
    ]
    can_spawn_cooldown: int = Field(ge=0, le=86400)


class NoiseTimers(StrictModConfigModel):
    reset_noise_min: Annotated[int, custom_value(86400, 240, "Ambient noises must not give it away.")]
    reset_noise_max: Annotated[int, custom_value(86400, 360, "Ambient noises must not give it away.")]


class LeaveTimers(StrictModConfigModel):
    time_until_leave: int = Field(ge=1, le=6000)
    time_until_leave_chase: int = Field(ge=1, le=600)


class Timers(StrictModConfigModel):
    surface_timer_multiplier: float = Field(ge=0.0, le=5.0)
    Spawn: SpawnTimers
    Noise: NoiseTimers
    Leave: LeaveTimers


class Dimensions(StrictModConfigModel):
    dimension_whitelist: list[ResourceLocation]


class Biomes(StrictModConfigModel):
    override_biome_datapack_config: bool
    surface_biomes_is_whitelist: bool
    surface_biomes: list[ResourceLocation]


class SpawnConditions(StrictModConfigModel):
    spawn_chance_per_tick: Annotated[
        float,
        custom_value(0.0000028, 0.005, "About 5 hours underground per spawn; survives restarts."),
    ]
    spawn_height: int
    allow_surface_spawn: bool
    sky_light_level: int = Field(ge=0, le=15)
    block_light_level: int = Field(ge=0, le=15)
    maximum_amount: Annotated[int, custom_value(1, 3, "Only one Cave Dweller can exist at a time.")]
    spawn_distance: int = Field(ge=0, le=64)
    check_path_to_spawn: bool
    dimensions: Dimensions = Field(alias="Dimensions")
    biomes: Biomes = Field(alias="Biomes")


class Behaviour(StrictModConfigModel):
    spotting_range: int = Field(ge=0, le=128)
    can_disable_shields: Annotated[
        bool, custom_value(True, False, "A shield must not keep the victim alive.")
    ]
    can_climb: bool
    can_break_door: bool
    break_door_time: int = Field(ge=1, le=60)
    allow_riding: bool
    target_invisible: bool


class Attributes(StrictModConfigModel):
    maximum_health: Annotated[float, custom_value(10000.0, 60.0, "Practically unkillable.")]
    attack_damage: Annotated[float, custom_value(1000.0, 6.0, "Kills any player in one hit.")]
    attack_speed: float = Field(ge=0.0, le=10.0)
    movement_speed: float = Field(ge=0.0, le=5.0)
    depth_strider_bonus: float = Field(ge=0.0, le=3.0)


class Misc(StrictModConfigModel):
    only_play_noise_to_target: Annotated[
        bool, custom_value(True, False, "Only the victim hears it, so nobody else can confirm.")
    ]


class CaveDwellerServerConfig(StrictModConfigModel):
    timers: Timers = Field(alias="Timers")
    spawn_conditions: SpawnConditions = Field(alias="Spawn Conditions")
    behaviour: Behaviour = Field(alias="Behaviour")
    attributes: Attributes = Field(alias="Attributes")
    misc: Misc = Field(alias="Misc")
