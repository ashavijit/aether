# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Project scaffolding command for ``aether new``."""

from __future__ import annotations

import json
from pathlib import Path

from aether_cli.commands.config_check import CLI_VERSION, DEFAULT_CONFIG_FILE


def new_project(name: str, *, base_dir: Path | None = None) -> int:
    """Create a modular Nest-like Aether application project."""
    root = (base_dir / name) if base_dir is not None else Path(name)
    if root.exists():
        raise ValueError(f"Path already exists: {root}")
    package_name = root.name.replace("-", "_")
    if not package_name.isidentifier():
        raise ValueError("Project name must form a valid Python package name")

    root.mkdir(parents=True)
    source = root / package_name
    source.mkdir()
    tests_dir = root / "tests"
    tests_dir.mkdir()

    (source / "__init__.py").write_text(
        "# Copyright (c) 2026 Aether contributors.\n"
        "# Version: 0.1.0\n"
        f'"""Application package for {package_name}."""\n',
        encoding="utf-8",
    )
    (source / "app_service.py").write_text(
        _app_service_template(package_name), encoding="utf-8"
    )
    (source / "app_controller.py").write_text(
        _app_controller_template(package_name), encoding="utf-8"
    )
    (source / "app_module.py").write_text(
        _app_module_template(package_name), encoding="utf-8"
    )
    (source / "main.py").write_text(_main_template(package_name), encoding="utf-8")

    (tests_dir / "__init__.py").write_text(
        "# Copyright (c) 2026 Aether contributors.\n# Version: 0.1.0\n",
        encoding="utf-8",
    )
    (tests_dir / "test_app_e2e.py").write_text(
        _e2e_test_template(package_name), encoding="utf-8"
    )

    (root / "pyproject.toml").write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
[build-system]
requires = ["setuptools>=69"]
build-backend = "setuptools.build_meta"

[project]
name = "{root.name.replace("_", "-")}"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["aether[cli,http,server]>=0.1.0"]

[tool.setuptools.packages.find]
where = ["."]
''',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        f"""<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# {root.name}

Install dependencies with `uv sync`, then run the ASGI app with:

```bash
uv run aether dev
```

Run end-to-end tests with:

```bash
uv run python -m unittest discover -s tests
```
""",
        encoding="utf-8",
    )
    (root / DEFAULT_CONFIG_FILE).write_text(
        json.dumps(
            {
                "_copyright": "Copyright (c) 2026 Aether contributors.",
                "_version": CLI_VERSION,
                "application": f"{package_name}.main:app",
                "environment": "development",
                "server": {"host": "127.0.0.1", "port": 8000, "workers": 1},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Created {root}")
    return 0


def _app_service_template(package_name: str) -> str:
    return f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Root application service."""

from __future__ import annotations

from aether import Injectable


@Injectable()
class AppService:
    """Provide root application greetings and status."""

    def get_hello(self) -> dict[str, str]:
        """Return the service greeting payload."""
        return {{"message": "Hello from {package_name}"}}
'''


def _app_controller_template(package_name: str) -> str:
    return f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Root HTTP controller."""

from __future__ import annotations

from aether_http import Controller, Get

from {package_name}.app_service import AppService


@Controller("/", tags=["app"])
class AppController:
    """Expose root application endpoints."""

    def __init__(self, app_service: AppService) -> None:
        """Inject the root application service."""
        self._app_service = app_service

    @Get("/")
    async def get_hello(self) -> dict[str, str]:
        """Return the root greeting response."""
        return self._app_service.get_hello()
'''


def _app_module_template(package_name: str) -> str:
    return f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Root module for {package_name}."""

from __future__ import annotations

from aether import Module

from {package_name}.app_controller import AppController
from {package_name}.app_service import AppService


@Module(
    controllers=[AppController],
    providers=[AppService],
)
class AppModule:
    """Compose feature modules and root providers."""
'''


def _main_template(package_name: str) -> str:
    return f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""ASGI application entry point."""

from __future__ import annotations

from aether import Application
from aether_http import ASGIAdapter

from {package_name}.app_module import AppModule


def create_app() -> ASGIAdapter:
    """Create the ASGI application instance."""
    application = Application.create(AppModule, title="{package_name}")
    return ASGIAdapter(application)


app = create_app()
'''


def _e2e_test_template(package_name: str) -> str:
    return f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""End-to-end HTTP tests for {package_name}."""

from __future__ import annotations

import unittest

from aether_testing import TestApplication

from {package_name}.app_module import AppModule


class AppE2ETests(unittest.IsolatedAsyncioTestCase):
    """Verify root HTTP endpoints end-to-end."""

    async def test_root_endpoint_returns_greeting(self) -> None:
        """Send GET / through TestHttpClient and verify JSON output."""
        async with TestApplication(AppModule, title="{package_name}") as test_app:
            client = test_app.create_http_client()
            response = await client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(), {{"message": "Hello from {package_name}"}}
            )
'''


__all__ = ["new_project"]
