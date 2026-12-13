# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Interactive DI container REPL for inspecting live Aether applications."""

from __future__ import annotations

import asyncio
import code
import importlib

from aether_config import ProjectConfig
from aether_core import Application, ApplicationState
from aether_core.metadata import module_metadata

from aether_cli.commands.config_check import validate_config


class ReplSession:
    """Interactive helper bound to a running ``Application`` container."""

    def __init__(
        self,
        application: Application,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Bind ``application`` and its running event ``loop``."""
        self.application = application
        self._loop = loop

    def get(self, token: object) -> object:
        """Resolve ``token`` synchronously from the running DI container."""
        return self._loop.run_until_complete(self.application.resolve(token))

    def debug(self) -> dict[str, list[str]]:
        """Return and print modules, providers, and controllers in the graph."""
        summary: dict[str, list[str]] = {}
        for module in self.application.graph.modules:
            metadata = module_metadata(module)
            items = [
                repr(item) for item in (*metadata.providers, *metadata.controllers)
            ]
            summary[module.__qualname__] = items
            print(f"{module.__qualname__}: {items}")
        return summary


def run_repl(
    config: ProjectConfig,
    *,
    debug_only: bool = False,
) -> int:
    """Boot the configured application and open an interactive DI REPL."""
    validate_config(config)
    target = _load_target(config.application)
    loop = asyncio.new_event_loop()
    app = _unwrap_application(target)
    started_here = app.state is ApplicationState.NEW
    try:
        if started_here:
            loop.run_until_complete(app.start())
        session = ReplSession(app, loop)
        if debug_only:
            session.debug()
            return 0
        namespace: dict[str, object] = {
            "app": app,
            "session": session,
            "get": session.get,
            "debug": session.debug,
        }
        code.interact(
            banner="Aether DI REPL — helpers: app, session, get(token), debug()",
            local=namespace,
        )
        return 0
    finally:
        if started_here and app.state is ApplicationState.RUNNING:
            loop.run_until_complete(app.close())
        loop.close()


def _unwrap_application(target: object) -> Application:
    if isinstance(target, Application):
        return target
    if isinstance(target, type):
        return Application(target)
    inner_app = getattr(target, "application", None)
    if isinstance(inner_app, Application):
        return inner_app
    raise TypeError(
        "application target must resolve to an Application, ASGIAdapter, or @Module"
    )


def _load_target(target: str) -> object:
    module_name, separator, attribute_name = target.partition(":")
    if not separator or not module_name or not attribute_name:
        raise ValueError("application must use the 'python_module:object' form")
    module = importlib.import_module(module_name)
    resolved: object = module
    for part in attribute_name.split("."):
        resolved = getattr(resolved, part)
    return resolved


__all__ = ["ReplSession", "run_repl"]
