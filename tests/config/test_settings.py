# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from aether_config import Settings, load_and_verify_project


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

    def test_every_example_backend_has_valid_config_and_lock(self) -> None:
        """Require every example backend to include and verify config + lock."""
        examples_root = Path(__file__).resolve().parents[2] / "examples"
        backend_dirs = [
            path
            for path in sorted(examples_root.iterdir())
            if path.is_dir() and not path.name.startswith("__")
        ]
        self.assertGreaterEqual(len(backend_dirs), 3)
        for backend_dir in backend_dirs:
            config_path = backend_dir / "aether.config.json"
            lock_path = backend_dir / "aether.lock"
            self.assertTrue(config_path.is_file(), f"Missing {config_path}")
            self.assertTrue(lock_path.is_file(), f"Missing {lock_path}")
            loaded = load_and_verify_project(config_path)
            self.assertIn(":", loaded.application)

    def test_verify_project_lock_rejects_missing_or_tampered_files(self) -> None:
        """Reject missing, malformed, or drifted lockfiles and manifests."""
        import hashlib

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg_path = root / "aether.config.json"
            cfg_bytes = json.dumps(
                {
                    "_copyright": "Copyright (c) 2026 Aether contributors.",
                    "_version": "0.1.0",
                    "application": "app.main:app",
                }
            ).encode("utf-8")
            cfg_path.write_bytes(cfg_bytes)

            # require_lock=False succeeds without lockfile; True fails
            cfg = load_and_verify_project(cfg_path, require_lock=False)
            self.assertEqual(cfg.application, "app.main:app")
            with self.assertRaisesRegex(ValueError, "aether.lock"):
                load_and_verify_project(cfg_path)

            lock_path = root / "aether.lock"
            lock_path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                load_and_verify_project(cfg_path)

            lock_path.write_text('{"format_version": 99}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "format_version"):
                load_and_verify_project(cfg_path)

            lock_path.write_text('{"format_version": 1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing required"):
                load_and_verify_project(cfg_path)

            uv_bytes = b"version = 1\n"
            uv_path = root / "uv.lock"
            uv_path.write_bytes(uv_bytes)
            cfg_sha = f"sha256:{hashlib.sha256(cfg_bytes).hexdigest()}"
            uv_sha = f"sha256:{hashlib.sha256(uv_bytes).hexdigest()}"
            base_lock = {
                "format_version": 1,
                "project": {
                    "config_file": "wrong.json",
                    "config_sha256": cfg_sha,
                    "application": "app.main:app",
                },
                "resolver": {"lockfile": "uv.lock", "lockfile_sha256": uv_sha},
                "packages": [{"name": "aether", "version": "0.1.0"}],
            }
            lock_path.write_text(json.dumps(base_lock), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "config_file"):
                load_and_verify_project(cfg_path)

            base_lock["project"]["config_file"] = "aether.config.json"  # type: ignore[index]
            base_lock["project"]["config_sha256"] = "sha256:bad"  # type: ignore[index]
            lock_path.write_text(json.dumps(base_lock), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from aether.lock"):
                load_and_verify_project(cfg_path)

            base_lock["project"]["config_sha256"] = cfg_sha  # type: ignore[index]
            base_lock["project"]["application"] = "other:app"  # type: ignore[index]
            lock_path.write_text(json.dumps(base_lock), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "application differs"):
                load_and_verify_project(cfg_path)

            base_lock["project"]["application"] = "app.main:app"  # type: ignore[index]
            base_lock["resolver"]["lockfile_sha256"] = "sha256:bad"  # type: ignore[index]
            lock_path.write_text(json.dumps(base_lock), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "uv.lock differs"):
                load_and_verify_project(cfg_path)

            uv_path.unlink()
            with self.assertRaisesRegex(ValueError, "is missing"):
                load_and_verify_project(cfg_path)
