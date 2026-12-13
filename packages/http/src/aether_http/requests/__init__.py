# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP request values and typed parameter-source markers."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from aether_http.exceptions import HTTPException


@dataclass(frozen=True, slots=True)
class Param:
    """Bind a handler argument from a named or same-named path parameter."""

    name: str | None = None


@dataclass(frozen=True, slots=True)
class Query:
    """Bind a handler argument from a query-string parameter."""

    name: str | None = None


@dataclass(frozen=True, slots=True)
class Header:
    """Bind a handler argument from a request header."""

    name: str | None = None


@dataclass(frozen=True, slots=True)
class Body:
    """Bind a handler argument from a JSON request body."""


@dataclass(frozen=True, slots=True)
class Form:
    """Bind a handler argument from a URL-encoded form request body."""

    name: str | None = None


@dataclass(frozen=True, slots=True)
class Cookies:
    """Bind a handler argument from a parsed HTTP ``Cookie`` header."""

    name: str | None = None


@dataclass(slots=True)
class Request:
    """Normalized request data passed to controllers and HTTP middleware."""

    scope: Mapping[str, object]
    body: bytes
    path_params: dict[str, str] = field(default_factory=dict)
    state: dict[str, object] = field(default_factory=dict)
    _json_loaded: bool = field(default=False, init=False, repr=False)
    _json_value: object = field(default=None, init=False, repr=False)
    _form_loaded: bool = field(default=False, init=False, repr=False)
    _form_value: dict[str, str] = field(default_factory=dict, init=False, repr=False)

    @property
    def method(self) -> str:
        """Return the uppercase HTTP method."""
        return str(self.scope.get("method", "GET")).upper()

    @property
    def path(self) -> str:
        """Return the path component of the requested URL."""
        return str(self.scope.get("path", "/"))

    @property
    def query_params(self) -> dict[str, str]:
        """Return query values, using the final value for repeated keys."""
        query_string = self.scope.get("query_string", b"")
        if not isinstance(query_string, bytes):
            return {}
        parsed = parse_qs(query_string.decode("latin-1"), keep_blank_values=True)
        return {key: values[-1] for key, values in parsed.items()}

    @property
    def query_list(self) -> dict[str, list[str]]:
        """Return all query values per key for repeated query parameters."""
        query_string = self.scope.get("query_string", b"")
        if not isinstance(query_string, bytes):
            return {}
        return parse_qs(query_string.decode("latin-1"), keep_blank_values=True)

    @property
    def cookies(self) -> dict[str, str]:
        """Return parsed cookie name/value pairs from the ``Cookie`` header."""
        raw = self.headers.get("cookie", "")
        if not raw:
            return {}
        jar: SimpleCookie = SimpleCookie()
        jar.load(raw)
        return {name: morsel.value for name, morsel in jar.items()}

    @property
    def headers(self) -> dict[str, str]:
        """Return lower-case decoded headers from the ASGI scope."""
        raw_headers = self.scope.get("headers", ())
        if not isinstance(raw_headers, (list, tuple)):
            return {}
        return {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in raw_headers
            if isinstance(key, bytes) and isinstance(value, bytes)
        }

    @property
    def url(self) -> str:
        """Return the request path and original query string."""
        query_string = self.scope.get("query_string", b"")
        if isinstance(query_string, bytes) and query_string:
            return f"{self.path}?{query_string.decode('latin-1')}"
        return self.path

    async def json(self) -> object:
        """Parse and cache the body as JSON, raising HTTP 400 on invalid input."""
        if not self._json_loaded:
            try:
                self._json_value = json.loads(self.body)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise HTTPException(
                    400, "Request body must contain valid JSON"
                ) from error
            self._json_loaded = True
        return self._json_value

    async def form(self) -> dict[str, str]:
        """Parse and cache a URL-encoded form body (HTTP 400 on invalid UTF-8)."""
        if not self._form_loaded:
            try:
                decoded = self.body.decode("utf-8")
            except UnicodeDecodeError as error:
                raise HTTPException(
                    400, "Form request body must be valid UTF-8"
                ) from error
            parsed = parse_qs(decoded, keep_blank_values=True)
            self._form_value = {key: values[-1] for key, values in parsed.items()}
            self._form_loaded = True
        return dict(self._form_value)


__all__ = ["Body", "Cookies", "Form", "Header", "Param", "Query", "Request"]
