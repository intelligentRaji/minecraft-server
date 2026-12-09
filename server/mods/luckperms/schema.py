"""Pydantic v2 validation schemas for LuckPerms (`contexts.json` and `luckperms.conf`)."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator, model_validator

from _bridge import StrictModConfigModel


class LuckPermsContextsConfig(StrictModConfigModel):
    """Schema for `contexts.json`."""

    static_contexts: dict[str, Any] = Field(alias="static-contexts")
    default_contexts: dict[str, Any] = Field(alias="default-contexts")


class LuckPermsDataSection(StrictModConfigModel):
    """Secret-guarded `data { ... }` credentials subset in `luckperms.conf`."""

    password: str | None = None
    mongodb_connection_uri: str | None = Field(default=None, alias="mongodb-connection-uri")

    @field_validator("password")
    @classmethod
    def _validate_password_empty(cls, value: str | None) -> str | None:
        if value is not None and value.strip():
            raise ValueError(
                "non-empty secret key 'data.password' must not be committed in luckperms.conf."
            )
        return value

    @field_validator("mongodb_connection_uri")
    @classmethod
    def _validate_mongo_uri_empty(cls, value: str | None) -> str | None:
        if value is not None and value.strip():
            raise ValueError(
                "non-empty secret key 'data.mongodb-connection-uri' must not be committed in luckperms.conf."
            )
        return value


class LuckPermsRedisSection(StrictModConfigModel):
    """Secret-guarded `redis { ... }` credentials subset in `luckperms.conf`."""

    password: str | None = None

    @field_validator("password")
    @classmethod
    def _validate_password_empty(cls, value: str | None) -> str | None:
        if value is not None and value.strip():
            raise ValueError(
                "non-empty secret key 'redis.password' must not be committed in luckperms.conf."
            )
        return value


class LuckPermsRabbitMqSection(StrictModConfigModel):
    """Secret-guarded `rabbitmq { ... }` subset in `luckperms.conf`."""

    enabled: bool = False
    password: str | None = None

    @model_validator(mode="after")
    def _validate_rabbitmq_secret_guard(self) -> LuckPermsRabbitMqSection:
        if self.password is not None and (self.enabled or self.password != "guest"):
            raise ValueError(
                "non-default secret key 'rabbitmq.password' "
                '(must remain "guest" with rabbitmq.enabled = false in committed configs).'
            )
        return self


class LuckPermsMetaFormatSection(StrictModConfigModel):
    """`meta-formatting.prefix` or `meta-formatting.suffix` section in `luckperms.conf`."""

    format: list[str] | None = None

    @field_validator("format")
    @classmethod
    def _validate_highest_only(cls, value: list[str] | None) -> list[str] | None:
        if value != ["highest"]:
            raise ValueError(
                f'must be ["highest"] (got {value!r}) so staff prefixes '
                "(&c&l[OWN] , &c[ADM] , &d[MOD] ) and FCM Clans priority-100 suffixes "
                "resolve deterministically."
            )
        return value


class LuckPermsMetaFormattingSection(StrictModConfigModel):
    """`meta-formatting { prefix { ... } suffix { ... } }` subset in `luckperms.conf`."""

    prefix: LuckPermsMetaFormatSection
    suffix: LuckPermsMetaFormatSection


class LuckPermsConfConfig(StrictModConfigModel):
    """Architectural invariants and secret guards extracted from HOCON `luckperms.conf`."""

    storage_method: str | None = Field(alias="storage-method")
    data: LuckPermsDataSection | None = None
    redis: LuckPermsRedisSection | None = None
    rabbitmq: LuckPermsRabbitMqSection | None = None
    meta_formatting: LuckPermsMetaFormattingSection = Field(alias="meta-formatting")

    @field_validator("storage_method")
    @classmethod
    def _validate_storage_method(cls, value: str | None) -> str | None:
        if value is None or value.lower() != "h2":
            raise ValueError(
                f'storage-method must be "h2" (got {value!r}) because live permissions, '
                "groups, and user metadata reside in luckperms-h2-v2.mv.db and are managed "
                "live via /lp commands."
            )
        return value
