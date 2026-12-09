"""Pydantic v2 validation schema for `config/vanillabackport-common.toml`."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from _bridge import FiniteNumber, StrictModConfigModel

TARGET_REL_PATH = "config/vanillabackport-common.toml"

RecipeMode = Literal["APPEND", "REPLACE", "IGNORE"]
RgbColor = Annotated[int, Field(ge=0, le=0xFFFFFF)]
UnitProbability = Annotated[FiniteNumber, Field(ge=0.0, le=1.0)]
NonNegativeFloat = Annotated[FiniteNumber, Field(ge=0.0)]
PositiveInt = Annotated[int, Field(gt=0)]
GtOneInt = Annotated[int, Field(gt=1)]


class TrickyTrialsSection(StrictModConfigModel):
    """`["Tricky Trials"]` table in `vanillabackport-common.toml`."""

    tuff_blocks: bool
    copper_blockset: bool


class ArmoredPawsSection(StrictModConfigModel):
    """`["Armored Paws"]` table in `vanillabackport-common.toml`."""

    armadillo: bool
    wolf_variants: bool
    updated_wolf_spawns: bool


class BundlesOfBraverySection(StrictModConfigModel):
    """`["Bundles of Bravery"]` table in `vanillabackport-common.toml`."""

    has_updated_bundles: bool
    bundle_loot: bool
    has_dyeable_bundle_recipe: bool
    inverted_bundle_controls: bool
    bundle_recipe: RecipeMode


class TheGardenAwakensSection(StrictModConfigModel):
    """`["The Garden Awakens"]` table in `vanillabackport-common.toml`."""

    resin: bool
    resin_loot: bool
    creaking: bool
    pale_garden: bool
    pale_trades: bool
    creaking_particle_color: RgbColor
    creaking_particle_reverse_color: RgbColor
    do_creaking_hearts_work_on_day: bool
    lead_recipe: RecipeMode
    saddle_recipe: RecipeMode


class SpringToLifeSection(StrictModConfigModel):
    """`["Spring to Life"]` table in `vanillabackport-common.toml`."""

    bushes: bool
    firefly_bushes: bool
    wildflowers: bool
    dry_grass: bool
    fallen_trees: bool
    leaf_litter: bool
    cactus_flowers: bool
    farm_animal_variants: bool
    wolf_sound_variants: bool
    camel_spawns: bool
    spring_trades: bool
    lodestone_loot: bool
    mob_variants_spawn_chance: UnitProbability
    cactus_flower_spawn_chance: UnitProbability
    lodestone_recipe: RecipeMode


class ChaseTheSkiesSection(StrictModConfigModel):
    """`["Chase the Skies"]` table in `vanillabackport-common.toml`."""

    dried_ghasts: bool
    leash_drop_connections: bool
    tears_music_disc: bool
    happy_ghast_speed_modifier: NonNegativeFloat
    modern_leashes: bool


class HotAsLavaSection(StrictModConfigModel):
    """`["Hot as Lava"]` table in `vanillabackport-common.toml`."""

    lava_chicken_music_disc: bool


class CopperAgeSection(StrictModConfigModel):
    """`["Copper Age"]` table in `vanillabackport-common.toml`."""

    has_copper_horse_armor_loot: bool
    has_copper_golems: bool
    golem_weathering_tick_from: PositiveInt
    golem_weathering_tick_to: PositiveInt
    golem_item_carry_amount: GtOneInt
    has_copper_nuggets: bool
    has_copper_toolset: bool
    has_weathering_lightning_rods: bool

    @model_validator(mode="after")
    def _validate_weathering_tick_range(self) -> CopperAgeSection:
        if self.golem_weathering_tick_from > self.golem_weathering_tick_to:
            raise ValueError(
                f'["Copper Age"].golem_weathering_tick_from ({self.golem_weathering_tick_from}) '
                f"must be <= golem_weathering_tick_to ({self.golem_weathering_tick_to}) because "
                "Copper Golem oxidation samples a random tick interval [from, to] and an inverted "
                "range breaks Forge's uniform random bound."
            )
        return self


class MountsOfMayhemSection(StrictModConfigModel):
    """`["Mounts of Mayhem"]` table in `vanillabackport-common.toml`."""

    has_parched_skeletons: bool
    has_camel_husks: bool
    has_nautilus: bool
    has_zombie_horses: bool
    zombie_nautilus_spawn_chance: UnitProbability
    has_nautilus_armor_loot: bool
    has_spears: bool
    can_mounts_float_while_ridden: bool


class ChaosCubedSection(StrictModConfigModel):
    """`["Chaos Cubed"]` table in `vanillabackport-common.toml`."""

    has_sulfur_caves: bool
    has_sulfur_springs: bool
    do_geysers_erupt: bool
    has_sulfur_cubes: bool
    do_sulfur_cubes_explode: bool
    do_sulfur_cubes_damage: bool
    do_merchant_trade_chaos_cubed_contents: bool
    has_bounce_music_disc: bool


class WildernessBoundSection(StrictModConfigModel):
    """`["Wilderness Bound"]` table in `vanillabackport-common.toml`."""

    has_dappled_forest: bool


class VanillaBackportCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/vanillabackport-common.toml`."""

    tricky_trials: TrickyTrialsSection = Field(alias="Tricky Trials")
    armored_paws: ArmoredPawsSection = Field(alias="Armored Paws")
    bundles_of_bravery: BundlesOfBraverySection = Field(alias="Bundles of Bravery")
    the_garden_awakens: TheGardenAwakensSection = Field(alias="The Garden Awakens")
    spring_to_life: SpringToLifeSection = Field(alias="Spring to Life")
    chase_the_skies: ChaseTheSkiesSection = Field(alias="Chase the Skies")
    hot_as_lava: HotAsLavaSection = Field(alias="Hot as Lava")
    copper_age: CopperAgeSection = Field(alias="Copper Age")
    mounts_of_mayhem: MountsOfMayhemSection = Field(alias="Mounts of Mayhem")
    chaos_cubed: ChaosCubedSection = Field(alias="Chaos Cubed")
    wilderness_bound: WildernessBoundSection = Field(alias="Wilderness Bound")
