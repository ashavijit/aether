# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import contextlib
import importlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether_cli import main
from aether_testing import ASGIApp, TestHttpClient


class CLIE2ETests(unittest.IsolatedAsyncioTestCase):
    """End-to-end tests for CLI scaffolding, generation, inspection, and booting."""

    async def test_new_generate_inspect_and_boot_generated_app(self) -> None:
        """Scaffold a project, generate a resource, inspect it, and serve GET /."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            workspace = Path(tmp_dir)
            project_dir = workspace / "demo-api"
            config_path = project_dir / "aether.config.json"

            previous_cwd = Path.cwd()
            try:
                os.chdir(workspace)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(["new", "demo-api"]), 0)
                    self.assertEqual(
                        main(["--config", str(config_path), "config-check"]), 0
                    )
                    self.assertEqual(
                        main(["--config", str(config_path), "g", "resource", "orders"]),
                        0,
                    )
                    self.assertEqual(
                        main(["--config", str(config_path), "g", "guard", "auth"]),
                        0,
                    )
                    self.assertEqual(
                        main(["--config", str(config_path), "g", "pipe", "trim"]),
                        0,
                    )
                    self.assertEqual(
                        main(["--config", str(config_path), "g", "gateway", "chat"]),
                        0,
                    )
            finally:
                os.chdir(previous_cwd)

            self.assertTrue((project_dir / "demo_api" / "app_module.py").is_file())
            self.assertTrue((project_dir / "demo_api" / "app_controller.py").is_file())
            self.assertTrue((project_dir / "demo_api" / "app_service.py").is_file())
            self.assertTrue((project_dir / "tests" / "test_app_e2e.py").is_file())
            self.assertTrue(
                (project_dir / "demo_api" / "orders" / "orders_module.py").is_file()
            )
            self.assertTrue(
                (project_dir / "demo_api" / "orders" / "orders_controller.py").is_file()
            )
            self.assertTrue(
                (project_dir / "demo_api" / "orders" / "orders_service.py").is_file()
            )
            self.assertTrue((project_dir / "demo_api" / "auth_guard.py").is_file())

            sys.path.insert(0, str(project_dir))
            try:
                routes_out = io.StringIO()
                with contextlib.redirect_stdout(routes_out):
                    self.assertEqual(
                        main(["--config", str(config_path), "inspect", "routes"]), 0
                    )
                self.assertIn("GET     /", routes_out.getvalue())

                module = importlib.import_module("demo_api.main")
                asgi_app: ASGIApp = module.app
                async with TestHttpClient(asgi_app) as client:
                    response = await client.get("/")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        response.json(), {"message": "Hello from demo_api"}
                    )
            finally:
                sys.path.remove(str(project_dir))
                for name in list(sys.modules):
                    if name == "demo_api" or name.startswith("demo_api."):
                        sys.modules.pop(name, None)

    async def test_modular_api_config_and_lock_are_valid(self) -> None:
        """Verify examples/modular_api/aether.config.json and aether.lock."""
        config_path = Path("examples/modular_api/aether.config.json")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--config", str(config_path), "config-check"]), 0)
            self.assertEqual(main(["--config", str(config_path), "doctor"]), 0)

        with patch(
            "aether_cli.commands.build.shutil.which", return_value="/usr/bin/uv"
        ):
            with patch("aether_cli.commands.build.subprocess.run") as run_build:
                run_build.return_value.returncode = 0
                self.assertEqual(main(["--config", str(config_path), "build"]), 0)

        with patch("aether_cli.commands.test.subprocess.run") as run_test:
            run_test.return_value.returncode = 0
            self.assertEqual(main(["test"]), 0)
            self.assertEqual(main(["test", "--coverage"]), 0)
