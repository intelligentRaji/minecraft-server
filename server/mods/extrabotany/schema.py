"""Pydantic v2 validation schema for `config/extrabotany-common.toml`."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

TARGET_REL_PATH = "config/extrabotany-common.toml"

INT32_MAX = 2_147_483_647
UUID_PATTERN = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

PosInt32 = Annotated[int, Field(ge=1, le=INT32_MAX)]
NonNegInt32 = Annotated[int, Field(ge=0, le=INT32_MAX)]
UnitFloat = Annotated[FiniteNumber, Field(ge=0.0, le=1.0)]
UuidStr = Annotated[str, Field(pattern=UUID_PATTERN)]


class TelemetrySection(StrictModConfigModel):
    """`[server.telemetry]` table in `extrabotany-common.toml`."""

    enableTelemetry: bool
    telemetryUUID: UuidStr


class GaiaSection(StrictModConfigModel):
    """`[server.gaia]` table in `extrabotany-common.toml`."""

    disableGaiaDisarm: bool
    gaiaSpawnUnCheckList: list[NonEmptyStr]


class FakePlayerSection(StrictModConfigModel):
    """`[server.fakePlayer]` table in `extrabotany-common.toml`."""

    fakePlayerId: NonEmptyStr


class TradeOrchidSection(StrictModConfigModel):
    """`[server.flower.tradeOrchid]` table."""

    maxMana: PosInt32
    manaCost: PosInt32
    cooldown: PosInt32
    discountPercentage: UnitFloat


class WoodieniaSection(StrictModConfigModel):
    """`[server.flower.woodienia]` table."""

    maxMana: PosInt32
    workManaCost: PosInt32
    range: Annotated[list[NonNegInt32], Field(min_length=3, max_length=3)]
    cooldown: PosInt32


class ReikarLilySection(StrictModConfigModel):
    """`[server.flower.reikarlily]` table."""

    maxMana: PosInt32
    produceCooldown: PosInt32
    produceMana: PosInt32
    passiveGenerateTime: PosInt32
    passiveGenerateMana: PosInt32
    spawnLightningCooldown: PosInt32


class BellflowerSection(StrictModConfigModel):
    """`[server.flower.bellflower]` table."""

    maxMana: PosInt32
    generateModify: Annotated[FiniteNumber, Field(ge=0.0, le=float(INT32_MAX))]


class AnnoyingFlowerSection(StrictModConfigModel):
    """`[server.flower.annoyingflower]` table."""

    maxMana: PosInt32
    fishingCost: PosInt32
    cooldown: PosInt32
    foodBoostMax: PosInt32
    foodBoostPerEat: PosInt32
    foodBoostCooldownMultiplier: UnitFloat


class MaxManaCooldownSection(StrictModConfigModel):
    """Flower table with `maxMana` and `cooldown` (`stonesia`, `edelweiss`)."""

    maxMana: PosInt32
    cooldown: PosInt32


class ResoncundSection(StrictModConfigModel):
    """`[server.flower.resoncund]` table."""

    maxMana: PosInt32
    lossPerHeard: PosInt32


class MaxManaProduceSection(StrictModConfigModel):
    """Flower table with `maxMana` and `produceMana`."""

    maxMana: PosInt32
    produceMana: PosInt32


class TwinstarSection(StrictModConfigModel):
    """`[server.flower.twinstar]` table."""

    maxMana: PosInt32
    maxTemperatureCap: PosInt32
    minTemperatureCap: NonNegInt32

    @model_validator(mode="after")
    def _validate_temperature_bounds(self) -> Self:
        if self.minTemperatureCap > self.maxTemperatureCap:
            raise ValueError(
                f"minTemperatureCap ({self.minTemperatureCap}) must be <= "
                f"maxTemperatureCap ({self.maxTemperatureCap}) because an inverted "
                "temperature range prevents Twinstar from accepting any fluid."
            )
        return self


class MaxManaOnlySection(StrictModConfigModel):
    """Flower table with only `maxMana` (`omniviolet`, `necrofleur`)."""

    maxMana: PosInt32


class SerenitianSection(StrictModConfigModel):
    """`[server.flower.serenitian]` table."""

    range: Annotated[int, Field(ge=1, le=16)]


class MirrowtuniaSection(StrictModConfigModel):
    """`[server.flower.mirrowtunia]` table."""

    maxMana: PosInt32
    effectCost: PosInt32


class ManalinkSection(StrictModConfigModel):
    """`[server.flower.manalink]` table."""

    transferSpeed: PosInt32


class EnchanterSection(StrictModConfigModel):
    """`[server.flower.enchanter]` table."""

    transformCost: PosInt32
    consumeSpeed: PosInt32


class FlowerSection(StrictModConfigModel):
    """`[server.flower]` table in `extrabotany-common.toml`."""

    tradeOrchid: TradeOrchidSection
    woodienia: WoodieniaSection
    reikarlily: ReikarLilySection
    bellflower: BellflowerSection
    annoyingflower: AnnoyingFlowerSection
    stonesia: MaxManaCooldownSection
    edelweiss: MaxManaCooldownSection
    resoncund: ResoncundSection
    sunshineLily: MaxManaProduceSection
    moonlightLily: MaxManaProduceSection
    twinstar: TwinstarSection
    omniviolet: MaxManaOnlySection
    tinkle: MaxManaProduceSection
    bloodEnchantress: MaxManaProduceSection
    serenitian: SerenitianSection
    mirrowtunia: MirrowtuniaSection
    necrofleur: MaxManaOnlySection
    manalink: ManalinkSection
    enchanter: EnchanterSection


class ServerSection(StrictModConfigModel):
    """`[server]` table in `extrabotany-common.toml`."""

    telemetry: TelemetrySection
    gaia: GaiaSection
    fakePlayer: FakePlayerSection
    flower: FlowerSection


class ExtraBotanyCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/extrabotany-common.toml`."""

    server: ServerSection
