# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether_cli import main


class CLITests(unittest.TestCase):
    """Exercise CLI configuration and production lock behavior."""

    def test_config_check_and_lock_detect_manifest_changes(self) -> None:
        """Validate a project and reject production startup after config drift."""
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "aether.config.json"
            config = {
                "_copyright": "Copyright (c) 2026 Aether contributors.",
                "_version": "0.1.0",
                "application": "examples.modular_api.main:app",
                "environment": "production",
                "server": {"host": "127.0.0.1", "port": 8000, "workers": 1},
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            (Path(directory) / "uv.lock").write_text(
                '''requires-python = ">=3.12"

[[package]]
name = "aether-core"
version = "0.1.0"
source = { editable = "../packages/core" }

[[package]]
name = "uvicorn"
version = "0.30.0"
source = { registry = "https://pypi.org/simple" }
[package.sdist]
url = "https://example.invalid/uvicorn.tar.gz"
hash = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

[[package.wheels]]
url = "https://example.invalid/uvicorn.whl"
hash = "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
''',
                encoding="utf-8",
            )
            (Path(directory) / "pyproject.toml").write_text(
                '[tool.uv.workspace]\nmembers = []\n', encoding="utf-8"
            )

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["--config", str(config_path), "config-check"]), 0
                )
                self.assertEqual(main(["--config", str(config_path), "lock"]), 0)

            lock = json.loads((Path(directory) / "aether.lock").read_text())
            locked_uvicorn = next(
                package for package in lock["packages"] if package["name"] == "uvicorn"
            )
            self.assertEqual(locked_uvicorn["version"], "0.30.0")
            self.assertEqual(len(locked_uvicorn["hashes"]), 2)

            with patch("aether_cli.commands.install.shutil.which", return_value="/usr/bin/uv"):
                with patch("aether_cli.commands.install.subprocess.run") as run:
                    run.return_value.returncode = 0
                    self.assertEqual(
                        main(["--config", str(config_path), "install"]), 0
                    )
            install_args = run.call_args.args[0]
            self.assertIn("--locked", install_args)
            self.assertIn("--all-packages", install_args)
            self.assertEqual(run.call_args.kwargs["cwd"], Path(directory))

            config["server"] = {
                "host": "127.0.0.1",
                "port": 9000,
                "workers": 1,
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                status = main(["--config", str(config_path), "start"])

        self.assertEqual(status, 1)
        self.assertIn("differs from aether.lock", errors.getvalue())

    def test_inspect_routes_reads_example_without_starting_application(self) -> None:
        """Print compiled declarations for the configured modular API."""
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "aether.config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "_copyright": "Copyright (c) 2026 Aether contributors.",
                        "_version": "0.1.0",
                        "application": "examples.modular_api.main:app",
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(
                    ["--config", str(config_path), "inspect", "routes"]
                )

        self.assertEqual(status, 0)
        self.assertIn("POST    /users", output.getvalue())
        self.assertIn("DELETE  /users/{user_id}", output.getvalue())

    def test_prod_generates_config_and_lock_and_installs_from_lock(self) -> None:
        """Generate production config + aether.lock and install pinned versions."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "aether.config.json"
            (root / "uv.lock").write_text(
                '''requires-python = ">=3.12"

[[package]]
name = "uvicorn"
version = "0.30.0"
source = { registry = "https://pypi.org/simple" }
[package.sdist]
url = "https://example.invalid/uvicorn.tar.gz"
hash = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
''',
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                status = main(
                    [
                        "--config",
                        str(config_path),
                        "prod",
                        "--app",
                        "examples.modular_api.main:app",
                        "--port",
                        "9090",
                        "--workers",
                        "4",
                    ]
                )
            self.assertEqual(status, 0)
            written_config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(written_config["environment"], "production")
            self.assertEqual(written_config["server"]["port"], 9090)
            self.assertEqual(written_config["server"]["workers"], 4)
            self.assertTrue((root / "aether.lock").is_file())

            with patch("aether_cli.commands.install.shutil.which", return_value="/usr/bin/uv"):
                with patch("aether_cli.commands.install.subprocess.run") as run:
                    run.return_value.returncode = 0
                    self.assertEqual(
                        main(["--config", str(config_path), "install", "--from-lock"]),
                        0,
                    )
            install_args = run.call_args.args[0]
            self.assertEqual(
                install_args,
                ["/usr/bin/uv", "pip", "install", "--no-deps", "uvicorn==0.30.0"],
            )
