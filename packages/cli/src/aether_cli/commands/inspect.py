# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Architecture inspection command for modules, providers, and routes."""

from __future__ import annotations

import importlib

from aether_config import ProjectConfig
from aether_core import build_module_graph
from aether_core.metadata import module_metadata

from aether_cli.commands.config_check import validate_config


def run_inspect(config: ProjectConfig, target: str) -> int:
    """Print compiled module, provider, or route metadata without starting the app."""
    validate_config(config)
    root_module = _load_root_module(config.application)
    graph = build_module_graph(root_module)
    if target == "modules":
        for module in graph.modules:
            print(module.__qualname__)
        return 0
    if target == "providers":
        for module in graph.modules:
            metadata = module_metadata(module)
            for provider in (*metadata.providers, *metadata.controllers):
                print(f"{module.__qualname__}: {provider!r}")
        return 0
    try:
        from aether_http.routing import Router
    except ImportError as error:
        raise RuntimeError("Install the HTTP extra to inspect routes") from error
    router = Router.from_modules(graph.modules)
    for route in router.routes:
        print(f"{route.method:7} {route.path}  {route.controller.__qualname__}")
    return 0


def _load_root_module(target: str) -> type:
    module_name, separator, attribute_name = target.partition(":")
    if not separator or not module_name or not attribute_name:
        raise ValueError("application must use the 'python_module:object' form")
    module = importlib.import_module(module_name)
    application = getattr(module, attribute_name)
    application = getattr(application, "application", application)
    root_module = getattr(application, "root_module", application)
    if not isinstance(root_module, type):
        raise ValueError(f"{target!r} does not identify an Aether app or module")
    return root_module


__all__ = ["run_inspect"]
