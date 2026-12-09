"""Pre-flight Pydantic v2 validation and canonical JSON rendering for datapacks."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .files import (
    DEFAULT_FORBIDDEN_SUFFIXES,
    check_forbidden_entries,
    collect_pack_files,
    validate_datapack_rel_path,
)
from .models import DatapackManifest, PackMcmeta, format_pydantic_error
from .secrets import scan_mapping_for_secrets, scan_text_for_secrets

BINARY_ALLOWED_SUFFIXES: tuple[str, ...] = (".png",)


def render_canonical_json(obj: object) -> bytes:
    """Serialize `obj` as deterministic, human-readable UTF-8 JSON with trailing newline."""
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def load_manifest(
    datapack_dir: Path,
    *,
    expected_slug: str | None = None,
) -> DatapackManifest:
    """Load, secret-scan, and validate `<datapack_dir>/manifest.toml` via Pydantic v2."""
    manifest_path = datapack_dir / "manifest.toml"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError(
            f"Missing or invalid manifest.toml in {datapack_dir} "
            "(every server/datapacks/<slug>/ slice must declare a regular manifest.toml)."
        )

    raw_bytes = manifest_path.read_bytes()
    try:
        parsed = tomllib.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"manifest.toml: invalid TOML syntax: {exc}") from exc

    errors = scan_mapping_for_secrets(parsed, "manifest.toml")
    try:
        manifest = DatapackManifest.model_validate(parsed)
    except ValidationError as exc:
        errors.extend(format_pydantic_error(exc, "manifest.toml"))
        manifest = None

    if manifest is not None and expected_slug is not None and manifest.slug != expected_slug:
        errors.append(
            f"manifest.toml [slug]: declared slug '{manifest.slug}' does not match "
            f"directory name '{expected_slug}'."
        )

    if errors:
        raise ValueError(
            "Datapack manifest validation failed:\n  - " + "\n  - ".join(errors)
        )
    assert manifest is not None
    return manifest


def load_toml_config[ModelT: BaseModel](
    config_path: Path,
    model_cls: type[ModelT],
    *,
    source_label: str | None = None,
) -> ModelT:
    """Load, secret-scan, and validate a declarative TOML config via Pydantic v2."""
    label = source_label or config_path.name
    if not config_path.is_file() or config_path.is_symlink():
        raise ValueError(
            f"Missing or invalid config file {label}: {config_path}"
        )

    raw_bytes = config_path.read_bytes()
    try:
        parsed = tomllib.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"{label}: invalid TOML syntax: {exc}") from exc

    errors = scan_mapping_for_secrets(parsed, label)
    try:
        validated = model_cls.model_validate(parsed)
    except ValidationError as exc:
        errors.extend(format_pydantic_error(exc, label))
        validated = None

    if errors:
        raise ValueError(
            f"Datapack config validation failed ({label}):\n  - " + "\n  - ".join(errors)
        )
    assert validated is not None
    return validated


def validate_rendered_datapack(
    rendered_files: Mapping[str, bytes],
    *,
    json_validators: Mapping[str, type[BaseModel]] | None = None,
    custom_validators: Mapping[str, Callable[[object], list[str]]] | None = None,
) -> dict[str, bytes]:
    """Validate an in-memory `{rel_posix: bytes}` datapack payload before placement."""
    errors: list[str] = []
    json_models = json_validators or {}
    custom_fns = custom_validators or {}

    if "pack.mcmeta" not in rendered_files:
        errors.append(
            "Missing required 'pack.mcmeta' in datapack payload "
            "(Minecraft ignores datapacks without a valid pack.mcmeta)."
        )

    for rel in sorted(rendered_files.keys()):
        errors.extend(validate_datapack_rel_path(rel))
        raw = rendered_files[rel]

        if rel.lower().endswith(BINARY_ALLOWED_SUFFIXES):
            continue

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{rel}: invalid UTF-8 encoding: {exc}")
            continue

        if rel == "pack.mcmeta" or rel.lower().endswith(".json"):
            try:
                parsed: object = json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"{rel}: invalid JSON syntax: {exc}")
                continue

            errors.extend(scan_mapping_for_secrets(parsed, rel))

            if rel == "pack.mcmeta":
                try:
                    PackMcmeta.model_validate(parsed)
                except ValidationError as exc:
                    errors.extend(format_pydantic_error(exc, rel))

            if rel in json_models:
                try:
                    json_models[rel].model_validate(parsed)
                except ValidationError as exc:
                    errors.extend(format_pydantic_error(exc, rel))

            if rel in custom_fns:
                errors.extend(custom_fns[rel](parsed))
        else:
            errors.extend(scan_text_for_secrets(text, rel))

    for expected_rel in sorted(set(json_models.keys()) | set(custom_fns.keys())):
        if expected_rel not in rendered_files:
            errors.append(
                f"Expected datapack file missing from payload: {expected_rel}"
            )

    if errors:
        raise ValueError(
            "Datapack payload validation failed:\n  - " + "\n  - ".join(errors)
        )

    return dict(rendered_files)


def validate_static_datapack(
    datapack_dir: Path,
    *,
    json_validators: Mapping[str, type[BaseModel]] | None = None,
    custom_validators: Mapping[str, Callable[[object], list[str]]] | None = None,
    forbidden_names: Iterable[str] = (),
    forbidden_suffixes: Iterable[str] = DEFAULT_FORBIDDEN_SUFFIXES,
) -> tuple[DatapackManifest, dict[str, bytes]]:
    """Validate a Mode A (`static`) datapack slice under `<datapack_dir>/pack/`."""
    manifest = load_manifest(datapack_dir, expected_slug=datapack_dir.name)
    if manifest.mode != "static":
        raise ValueError(
            f"manifest.toml [mode]: expected 'static' for validate_static_datapack "
            f"(got {manifest.mode!r})."
        )

    pack_dir = datapack_dir / "pack"
    if not pack_dir.is_dir() or pack_dir.is_symlink():
        raise ValueError(
            f"Static datapack '{manifest.slug}' is missing regular directory: {pack_dir}"
        )

    errors = check_forbidden_entries(
        pack_dir,
        forbidden_names=forbidden_names,
        forbidden_suffixes=forbidden_suffixes,
    )
    files_map, collect_errors = collect_pack_files(pack_dir)
    errors.extend(collect_errors)
    if errors:
        raise ValueError(
            f"Datapack '{manifest.slug}' filesystem validation failed:\n  - "
            + "\n  - ".join(errors)
        )

    raw_payload = {rel: path.read_bytes() for rel, path in files_map.items()}
    validated_payload = validate_rendered_datapack(
        raw_payload,
        json_validators=json_validators,
        custom_validators=custom_validators,
    )
    return manifest, validated_payload
