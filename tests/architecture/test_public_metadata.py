# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import ast
import json
import tomllib
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import get_type_hints

from aether_http import Controller

ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOTS = [ROOT / "packages", ROOT / "examples"]


class PublicMetadataTests(unittest.TestCase):
    def test_repository_files_have_copyright_and_version_headers(self) -> None:
        extensions = {".py", ".toml", ".md", ".typed", ".json", ".lock"}
        ignored_dirs = {
            ".git",
            ".venv",
            ".uv",
            ".mypy_cache",
            ".ruff_cache",
            ".pytest_cache",
            "__pycache__",
            "target",
        }
        files = [
            path
            for path in ROOT.rglob("*")
            if path.is_file()
            and path.name not in {"Cargo.lock", "settings.json", "uv.lock"}
            and not any(part in ignored_dirs for part in path.parts)
            and path.suffix in extensions
        ]
        self.assertTrue(files)

        for path in files:
            header = "\n".join(path.read_text().splitlines()[:4])
            with self.subTest(path=path):
                if path.suffix == ".lock" or (
                    path.suffix == ".json"
                    and path.name not in {"settings.json", "pyrightconfig.json"}
                ):
                    metadata = json.loads(path.read_text())
                    self.assertEqual(
                        metadata["_copyright"],
                        "Copyright (c) 2026 Aether contributors.",
                    )
                    self.assertEqual(metadata["_version"], "0.1.0")
                else:
                    self.assertIn("Copyright (c) 2026 Aether contributors.", header)
                    self.assertRegex(header, r"Version:\s+\d+\.\d+\.\d+")

    def test_public_python_classes_and_callables_have_docstrings(self) -> None:
        production_files = [
            path
            for source_root in SOURCE_ROOTS
            for path in source_root.rglob("*.py")
            if "__pycache__" not in path.parts
        ]

        for path in production_files:
            module = ast.parse(path.read_text(), filename=str(path))
            for node in module.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not node.name.startswith("_"):
                        self.assertIsNotNone(
                            ast.get_docstring(node), f"{path}:{node.name}"
                        )
                elif isinstance(node, ast.ClassDef):
                    if node.name.startswith("_"):
                        continue
                    self.assertIsNotNone(ast.get_docstring(node), f"{path}:{node.name}")
                    for member in node.body:
                        if not isinstance(
                            member, (ast.FunctionDef, ast.AsyncFunctionDef)
                        ):
                            continue
                        public = not member.name.startswith("_") or member.name in {
                            "__init__",
                            "__call__",
                        }
                        if public:
                            self.assertIsNotNone(
                                ast.get_docstring(member),
                                f"{path}:{node.name}.{member.name}",
                            )

    def test_distribution_versions_are_declared_once_in_package_roots(self) -> None:
        packages = {
            "aether": "aether",
            "core": "aether_core",
            "di": "aether_di",
            "http": "aether_http",
            "config": "aether_config",
            "cli": "aether_cli",
            "testing": "aether_testing",
            "events": "aether_events",
            "jobs": "aether_jobs",
            "integrations/database": "aether_database",
            "integrations/redis": "aether_redis",
        }
        expected_version: str | None = None
        for directory, import_name in packages.items():
            package_root = ROOT / "packages" / directory
            project = tomllib.loads((package_root / "pyproject.toml").read_text())
            source = ast.parse(
                (package_root / "src" / import_name / "__init__.py").read_text()
            )
            assignments = [
                node
                for node in source.body
                if isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "__version__"
                    for target in node.targets
                )
            ]
            with self.subTest(distribution=project["project"]["name"]):
                self.assertEqual(project["project"]["dynamic"], ["version"])
                self.assertEqual(
                    project["tool"]["setuptools"]["dynamic"]["version"]["attr"],
                    f"{import_name}.__version__",
                )
                self.assertEqual(len(assignments), 1)
                version_value = ast.literal_eval(assignments[0].value)
                if expected_version is None:
                    expected_version = version_value
                self.assertEqual(version_value, expected_version)

    def test_language_server_paths_cover_each_src_distribution(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text())
        source_paths = {
            *(
                f"packages/{directory}/src"
                for directory in (
                    "aether",
                    "core",
                    "di",
                    "http",
                    "config",
                    "cli",
                    "testing",
                    "events",
                    "jobs",
                    "integrations/database",
                    "integrations/redis",
                )
            ),
            "packages/native/python",
        }
        pyright_paths = set(config["tool"]["pyright"]["extraPaths"])
        mypy_paths = set(config["tool"]["mypy"]["mypy_path"])

        self.assertEqual(pyright_paths, source_paths)
        self.assertEqual(mypy_paths, source_paths)

        pyright_config = json.loads(
            "\n".join((ROOT / "pyrightconfig.json").read_text().splitlines()[2:])
        )
        self.assertEqual(set(pyright_config["extraPaths"]), source_paths)

        vscode_settings = json.loads(
            "\n".join((ROOT / ".vscode" / "settings.json").read_text().splitlines()[2:])
        )
        self.assertEqual(
            set(vscode_settings["python.analysis.extraPaths"]),
            {f"${{workspaceFolder}}/{path}" for path in source_paths},
        )

    def test_controller_decorator_exposes_typed_openapi_tags(self) -> None:
        """Keep decorator keyword types visible to IDE hover and completion."""
        self.assertEqual(
            get_type_hints(Controller)["tags"],
            Sequence[str] | None,
        )

    def test_no_typing_any_in_packages_or_examples(self) -> None:
        """Enforce zero usage of typing.Any across packages and examples."""
        production_files = [
            path
            for source_root in SOURCE_ROOTS
            for path in source_root.rglob("*.py")
            if "__pycache__" not in path.parts
        ]
        for path in production_files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "typing":
                    imported = [alias.name for alias in node.names]
                    self.assertNotIn("Any", imported, f"{path}: imports typing.Any")
                if isinstance(node, ast.Attribute) and node.attr == "Any":
                    if isinstance(node.value, ast.Name) and node.value.id == "typing":
                        self.fail(f"{path}: references typing.Any")
