# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Test application wrapper with provider overrides and HTTP client creation."""

from __future__ import annotations

from typing import TypeVar, overload

from aether_core import Application
from aether_di import Provider, Token

from aether_testing.http import TestHttpClient

T = TypeVar("T")


class TestApplication:
    """Manage an application instance and provider overrides in async tests."""

    def __init__(
        self,
        root_module: type,
        *,
        title: str | None = None,
        version: str | None = None,
        shutdown_timeout: float | None = 10.0,
    ) -> None:
        """Prepare a test application and its optional shutdown timeout."""
        self._root_module = root_module
        self._title = title
        self._version = version
        self._shutdown_timeout = shutdown_timeout
        self._overrides: dict[tuple[type | None, object], Provider] = {}
        self._application: Application | None = None

    @property
    def application(self) -> Application:
        """Return the active application instance."""
        if self._application is None:
            raise RuntimeError("TestApplication must be entered before use")
        return self._application

    def override(
        self,
        token: object,
        provider: Provider,
        *,
        module: type | None = None,
    ) -> TestApplication:
        """Replace a provider before entry; specify module for repeated tokens.

        Args:
            token: Provider token to override.
            provider: Replacement ``Provider`` whose ``provide`` matches ``token``.
            module: Optional owning module when ``token`` appears in multiple modules.

        Returns:
            This ``TestApplication`` instance for fluent chaining.

        Raises:
            RuntimeError: If called after entering the async context.
            ValueError: If ``provider.provide`` does not match ``token``.
        """
        if self._application is not None:
            raise RuntimeError("Provider overrides must be set before entering")
        if provider.provide != token:
            raise ValueError(
                f"Override provider token {provider.provide!r} must match {token!r}"
            )
        self._overrides[(module, token)] = provider
        return self

    def override_value(
        self,
        token: object,
        value: object,
        *,
        module: type | None = None,
    ) -> TestApplication:
        """Convenience method for replacing a provider with a test value."""
        return self.override(
            token,
            Provider(provide=token, use_value=value),
            module=module,
        )

    async def __aenter__(self) -> TestApplication:
        """Apply overrides and start the test application."""
        if self._application is not None:
            raise RuntimeError("TestApplication cannot be entered more than once")
        self._application = Application(
            self._root_module,
            title=self._title,
            version=self._version,
            shutdown_timeout=self._shutdown_timeout,
            provider_overrides=self._overrides,
        )
        try:
            await self._application.start()
        except BaseException:
            self._application = None
            raise
        return self

    async def __aexit__(self, *_: object) -> None:
        """Close the test application and release provider resources."""
        if self._application is not None:
            await self._application.close()
            self._application = None

    @overload
    async def resolve(self, token: type[T]) -> T:
        """Resolve a class provider from the active test application."""

    @overload
    async def resolve(self, token: Token[T]) -> T:
        """Resolve a typed ``Token`` from the active test application."""

    @overload
    async def resolve(self, token: object) -> object:
        """Resolve an arbitrary token from the active test application."""

    async def resolve(self, token: object) -> object:
        """Resolve a provider from the active test application."""
        return await self.application.resolve(token)

    def create_http_client(
        self,
        *,
        openapi_url: str | None = "/openapi.json",
        docs_url: str | None = "/docs",
        redoc_url: str | None = "/redoc",
    ) -> TestHttpClient:
        """Build an in-process ``TestHttpClient`` bound to this running app.

        Args:
            openapi_url: OpenAPI JSON endpoint path, or ``None`` to disable.
            docs_url: Swagger UI endpoint path, or ``None`` to disable.
            redoc_url: ReDoc endpoint path, or ``None`` to disable.

        Returns:
            A ``TestHttpClient`` ready to dispatch ASGI HTTP requests.

        Raises:
            RuntimeError: If ``aether-http`` is not installed.
        """
        try:
            from aether_http import ASGIAdapter
        except ImportError as error:
            raise RuntimeError(
                "Install aether-http to use TestApplication.create_http_client()"
            ) from error
        adapter = ASGIAdapter(
            self.application,
            openapi_url=openapi_url,
            docs_url=docs_url,
            redoc_url=redoc_url,
        )
        return TestHttpClient(adapter)


__all__ = ["TestApplication"]
