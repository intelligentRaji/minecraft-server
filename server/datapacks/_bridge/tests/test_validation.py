"""Unit tests for TOML/JSON Pydantic v2 validation in `datapacks/_bridge/validation.py`."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DATAPACKS_DIR = Path(__file__).resolve().parents[2]
if str(DATAPACKS_DIR) not in sys.path:
    sys.path.insert(0, str(DATAPACKS_DIR))

from _bridge.validation import (  # noqa: E402
    load_manifest,
    load_toml_config,
    render_canonical_json,
    validate_rendered_datapack,
    validate_static_datapack,
)


class _DummyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    multiplier: int = Field(ge=1, le=4)


class _DummyRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    type: str


class TestBridgeValidation(unittest.TestCase):
    """Verify manifest, TOML config, static pack, and secret-guard validation."""

    def test_load_manifest_enforces_slug_match_and_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = Path(tmp) / "my_pack"
            dp_dir.mkdir()
            (dp_dir / "manifest.toml").write_text(
                'slug = "other_pack"\n'
                'description = "Mismatch"\n'
                "pack_format = 15\n"
                'mode = "static"\n'
                "required_mods = []\n"
                'reload_scope = "reload"\n',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                load_manifest(dp_dir, expected_slug="my_pack")
            self.assertIn("does not match directory name", str(ctx.exception))

    def test_load_toml_config_validates_with_pydantic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text("multiplier = 2\n", encoding="utf-8")
            parsed = load_toml_config(cfg, _DummyConfig)
            self.assertEqual(parsed.multiplier, 2)

            cfg.write_text("multiplier = 9\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                load_toml_config(cfg, _DummyConfig)
            self.assertIn("multiplier", str(ctx.exception))

    def test_validate_rendered_datapack_checks_pack_mcmeta_models_and_secrets(self) -> None:
        good_payload = {
            "pack.mcmeta": render_canonical_json(
                {"pack": {"pack_format": 15, "description": "Valid"}}
            ),
            "data/demo/recipes/stick.json": render_canonical_json({"type": "minecraft:crafting"}),
        }
        validated = validate_rendered_datapack(
            good_payload,
            json_validators={"data/demo/recipes/stick.json": _DummyRecipe},
        )
        self.assertEqual(set(validated.keys()), set(good_payload.keys()))

        # Secret inside JSON fails
        leaked = dict(good_payload)
        leaked["data/demo/recipes/stick.json"] = render_canonical_json({
            "type": "https://discord.com/api/webhooks/123456/secret_token_here"
        })
        with self.assertRaises(ValueError) as ctx:
            validate_rendered_datapack(leaked)
        self.assertIn("Discord Webhook URL", str(ctx.exception))

        # Secret inside .mcfunction fails
        leaked_fn = dict(good_payload)
        leaked_fn["data/demo/functions/init.mcfunction"] = (
            b"say -----BEGIN RSA PRIVATE KEY-----\n"
        )
        with self.assertRaises(ValueError) as ctx:
            validate_rendered_datapack(leaked_fn)
        self.assertIn("Private Key", str(ctx.exception))

    def test_validate_static_datapack_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = Path(tmp) / "demo_static"
            (dp_dir / "pack" / "data" / "demo" / "recipes").mkdir(parents=True)
            (dp_dir / "manifest.toml").write_text(
                'slug = "demo_static"\n'
                'description = "Demo static datapack"\n'
                "pack_format = 15\n"
                'mode = "static"\n'
                "required_mods = []\n"
                'reload_scope = "reload"\n',
                encoding="utf-8",
            )
            (dp_dir / "pack" / "pack.mcmeta").write_bytes(
                render_canonical_json({"pack": {"pack_format": 15, "description": "Demo"}})
            )
            (dp_dir / "pack" / "data" / "demo" / "recipes" / "r.json").write_bytes(
                render_canonical_json({"type": "minecraft:smelting"})
            )

            manifest, payload = validate_static_datapack(
                dp_dir,
                json_validators={"data/demo/recipes/r.json": _DummyRecipe},
            )
            self.assertEqual(manifest.slug, "demo_static")
            self.assertIn("data/demo/recipes/r.json", payload)


if __name__ == "__main__":
    unittest.main()
