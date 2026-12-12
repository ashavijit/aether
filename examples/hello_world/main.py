# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio

from aether import Application, Injectable, Module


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
    """Start the example app, resolve its service, and close cleanly."""
    app = Application.create(AppModule, title="Aether hello world")
    await app.start()
    try:
        greetings = await app.resolve(GreetingService)
        print(await greetings.greet("world"))
    finally:
        await app.close()


if __name__ == "__main__":
    asyncio.run(main())
