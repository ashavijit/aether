# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from aether_config import Settings


@dataclass(frozen=True, slots=True)
class DatabaseSettings(Settings):
    """Test settings for a nested database connection."""

    host: str = "localhost"
    port: int = 5432


@dataclass(frozen=True, slots=True)
class TestSettings(Settings):
    """Test settings combining environment and nested values."""

    debug: bool = False
    database: DatabaseSettings = DatabaseSettings()


class SettingsTests(unittest.TestCase):
    """Verify typed JSON loading and environment override precedence."""

    def test_nested_settings_and_environment_override(self) -> None:
        """Parse nested settings and let prefixed environment values win."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps({"debug": False, "database": {"host": "db"}}),
                encoding="utf-8",
            )
            settings = TestSettings.load(
                file=path,
                env_prefix="APP",
                environ={"APP__DEBUG": "true", "APP__DATABASE__PORT": "6432"},
            )

        self.assertTrue(settings.debug)
        self.assertEqual(settings.database.host, "db")
        self.assertEqual(settings.database.port, 6432)

    def test_unknown_fields_and_invalid_types_are_rejected(self) -> None:
        """Report unknown JSON keys and values with the setting path."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"debug": "sometimes"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "TestSettings.debug"):
                TestSettings.load(file=path, env_prefix="APP", environ={})

            path.write_text('{"unexpected": 1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                TestSettings.load(file=path, env_prefix="APP", environ={})
