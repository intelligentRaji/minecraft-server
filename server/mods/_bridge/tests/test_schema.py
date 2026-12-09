"""Unit tests for `mods/_bridge/schema.py`."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from pydantic import Field, ValidationError

MODS_DIR = Path(__file__).resolve().parent.parent.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from _bridge.schema import (  # noqa: E402
    FiniteNumber,
    NonEmptyStr,
    ResourceLocation,
    StrictModConfigModel,
    format_pydantic_error,
    validate_pydantic_model,
)


class BridgeSchemaTest(unittest.TestCase):
    def test_strict_mod_config_model_and_annotated_types(self) -> None:
        class SampleConfig(StrictModConfigModel):
            dimension: ResourceLocation
            label: NonEmptyStr
            multiplier: FiniteNumber = Field(ge=0.0)
            enabled: bool

        valid = {
            "dimension": "minecraft:overworld",
            "label": "normal",
            "multiplier": 1,
            "enabled": True,
        }
        self.assertEqual(validate_pydantic_model(valid, SampleConfig, "sample.toml"), [])
        self.assertEqual(
            validate_pydantic_model({**valid, "multiplier": 1.5}, SampleConfig, "sample.toml"),
            [],
        )

        # Extra key rejected
        extra_errors = validate_pydantic_model(
            {**valid, "extra": 1}, SampleConfig, "sample.toml"
        )
        self.assertEqual(len(extra_errors), 1)
        self.assertIn("sample.toml [extra]:", extra_errors[0])

        # Bool rejected for FiniteNumber
        bool_errors = validate_pydantic_model(
            {**valid, "multiplier": True}, SampleConfig, "sample.toml"
        )
        self.assertTrue(bool_errors)
        self.assertIn("sample.toml [multiplier]:", bool_errors[0])

        # NaN, Inf, and negative rejected for FiniteNumber with ge=0.0
        for bad_num in (float("nan"), float("inf"), -0.1):
            num_errors = validate_pydantic_model(
                {**valid, "multiplier": bad_num}, SampleConfig, "sample.toml"
            )
            self.assertTrue(num_errors, f"Expected error for {bad_num!r}")
            self.assertIn("sample.toml [multiplier]:", num_errors[0])

        # Whitespace-only NonEmptyStr rejected
        blank_errors = validate_pydantic_model(
            {**valid, "label": "   "}, SampleConfig, "sample.toml"
        )
        self.assertTrue(blank_errors)
        self.assertIn("non-empty, non-whitespace string", blank_errors[0])

        # Invalid ResourceLocation rejected
        loc_errors = validate_pydantic_model(
            {**valid, "dimension": "Overworld"}, SampleConfig, "sample.toml"
        )
        self.assertTrue(loc_errors)
        self.assertIn("sample.toml [dimension]:", loc_errors[0])

        # format_pydantic_error formats root errors cleanly
        with self.assertRaises(ValidationError) as ctx:
            SampleConfig.model_validate("not-a-dict")
        formatted = format_pydantic_error(ctx.exception, "sample.toml")
        self.assertEqual(len(formatted), 1)
        self.assertIn("sample.toml [<root>]:", formatted[0])


if __name__ == "__main__":
    unittest.main()
