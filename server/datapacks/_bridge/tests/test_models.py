"""Unit tests for Pydantic v2 models in `datapacks/_bridge/models.py`."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from pydantic import BaseModel, ValidationError

DATAPACKS_DIR = Path(__file__).resolve().parents[2]
if str(DATAPACKS_DIR) not in sys.path:
    sys.path.insert(0, str(DATAPACKS_DIR))

from _bridge.models import (  # noqa: E402
    DatapackManifest,
    PackMcmeta,
    ResourceLocation,
    format_pydantic_error,
)


class _SampleResourceModel(BaseModel):
    biome: ResourceLocation


class TestBridgeModels(unittest.TestCase):
    """Verify strict Pydantic v2 validation for manifest, pack.mcmeta, and resource IDs."""

    def test_valid_manifest_accepts_compiled_and_static_modes(self) -> None:
        manifest = DatapackManifest.model_validate({
            "slug": "tf_larger_biomes",
            "description": "Scale Twilight Forest biomes",
            "pack_format": 15,
            "mode": "compiled",
            "required_mods": ["twilightforest"],
            "reload_scope": "restart_new_chunks",
        })
        self.assertEqual(manifest.slug, "tf_larger_biomes")
        self.assertEqual(manifest.pack_format, 15)
        self.assertEqual(manifest.required_mods, ["twilightforest"])

    def test_manifest_rejects_wrong_pack_format(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            DatapackManifest.model_validate({
                "slug": "bad_pack",
                "description": "Wrong pack format",
                "pack_format": 18,
                "mode": "static",
                "required_mods": [],
                "reload_scope": "reload",
            })
        lines = format_pydantic_error(ctx.exception, "manifest.toml")
        self.assertTrue(any("pack_format" in line for line in lines))

    def test_manifest_rejects_extra_keys_and_non_strict_types(self) -> None:
        with self.assertRaises(ValidationError):
            DatapackManifest.model_validate({
                "slug": "bad_pack",
                "description": "Has unknown key",
                "pack_format": 15,
                "mode": "static",
                "required_mods": [],
                "reload_scope": "reload",
                "unexpected_key": True,
            })

        with self.assertRaises(ValidationError):
            DatapackManifest.model_validate({
                "slug": "bad_pack",
                "description": "String pack format",
                "pack_format": "15",
                "mode": "static",
                "required_mods": [],
                "reload_scope": "reload",
            })

    def test_manifest_rejects_uppercase_slug_and_minecraft_in_required_mods(self) -> None:
        with self.assertRaises(ValidationError):
            DatapackManifest.model_validate({
                "slug": "BadSlug",
                "description": "Uppercase slug",
                "pack_format": 15,
                "mode": "static",
                "required_mods": [],
                "reload_scope": "reload",
            })

        with self.assertRaises(ValidationError):
            DatapackManifest.model_validate({
                "slug": "vanilla_pack",
                "description": "Should not list minecraft",
                "pack_format": 15,
                "mode": "static",
                "required_mods": ["minecraft"],
                "reload_scope": "reload",
            })

    def test_manifest_rejects_duplicate_required_mods(self) -> None:
        with self.assertRaises(ValidationError):
            DatapackManifest.model_validate({
                "slug": "dup_mods",
                "description": "Duplicate mod IDs",
                "pack_format": 15,
                "mode": "static",
                "required_mods": ["create", "create"],
                "reload_scope": "reload",
            })

    def test_pack_mcmeta_requires_format_15_and_non_empty_description(self) -> None:
        valid = PackMcmeta.model_validate({
            "pack": {"pack_format": 15, "description": "Valid 1.20.1 pack"}
        })
        self.assertEqual(valid.pack.pack_format, 15)

        with self.assertRaises(ValidationError):
            PackMcmeta.model_validate({"pack": {"pack_format": 15, "description": "   "}})

        with self.assertRaises(ValidationError):
            PackMcmeta.model_validate({"pack": {"pack_format": 12, "description": "Old"}})

    def test_resource_location_enforces_lowercase_namespace_and_path(self) -> None:
        ok = _SampleResourceModel.model_validate({"biome": "twilightforest:dark_forest"})
        self.assertEqual(ok.biome, "twilightforest:dark_forest")

        with self.assertRaises(ValidationError):
            _SampleResourceModel.model_validate({"biome": "TwilightForest:dark_forest"})

        with self.assertRaises(ValidationError):
            _SampleResourceModel.model_validate({"biome": "missing_namespace"})


if __name__ == "__main__":
    unittest.main()
