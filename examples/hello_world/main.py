# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
from pathlib import Path

from aether import Application, Injectable, Module
from aether_config import load_and_verify_project


@Injectable()
class GreetingService:
    """Build short greeting messages for callers."""

    async def greet(self, name: str) -> str:
        """Return a friendly greeting addressed to ``name``."""
        return f"Hello, {name}!"


@Module(
    providers=[GreetingService],
    exports=[GreetingService],
)
class GreetingModule:
    """Provide and export greeting operations."""


@Module(imports=[GreetingModule])
class AppModule:
    """Compose the runnable example."""


async def main() -> None:
    """Load config + lockfile, start the app, resolve service, and close cleanly."""
    project = load_and_verify_project(Path(__file__).with_name("aether.config.json"))
    app = Application.create(
        AppModule,
        title=f"Aether hello world ({project.environment})",
    )
    await app.start()
    try:
        greetings = await app.resolve(GreetingService)
        print(await greetings.greet("world"))
    finally:
        await app.close()


if __name__ == "__main__":
    asyncio.run(main())
