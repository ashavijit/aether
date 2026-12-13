# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP response values and standard JSON/text response helpers."""

from __future__ import annotations

import importlib
import json
import mimetypes
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum
from pathlib import Path

try:
    _orjson_mod = importlib.import_module("orjson")
    _orjson_dumps: Callable[..., bytes] | None = getattr(_orjson_mod, "dumps", None)
except ImportError:
    _orjson_dumps = None


@dataclass(frozen=True, slots=True)
class Response:
    """An HTTP status, encoded body, and response headers."""

    body: bytes = b""
    status_code: int = 200
    headers: tuple[tuple[bytes, bytes], ...] = ()


def encode_json_bytes(content: object, *, compact: bool = False) -> bytes:
    """Serialize ``content`` to UTF-8 JSON bytes without constructing a Response."""
    if _orjson_dumps is not None:
        return _orjson_dumps(content, default=_json_default)
    if compact:
        return json.dumps(content, separators=(",", ":"), default=_json_default).encode(
            "utf-8"
        )
    return json.dumps(content, default=_json_default).encode("utf-8")


def JSONResponse(
    content: object,
    *,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Encode JSON content and return a response with the JSON media type."""
    response_headers = ((b"content-type", b"application/json; charset=utf-8"), *headers)
    return Response(
        body=encode_json_bytes(content),
        status_code=status_code,
        headers=response_headers,
    )


def TextResponse(
    content: str,
    *,
    status_code: int = 200,
    media_type: str = "text/plain; charset=utf-8",
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Encode text content and return a response with its media type."""
    response_headers = ((b"content-type", media_type.encode("latin-1")), *headers)
    return Response(
        body=content.encode("utf-8"),
        status_code=status_code,
        headers=response_headers,
    )


def RedirectResponse(
    url: str,
    *,
    status_code: int = 302,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Return an HTTP redirect response pointing to ``url``."""
    response_headers = ((b"location", url.encode("latin-1")), *headers)
    return Response(body=b"", status_code=status_code, headers=response_headers)


@dataclass(frozen=True, slots=True)
class StreamingResponse:
    """An HTTP response streaming async ``bytes`` chunks over ASGI."""

    content: AsyncIterator[bytes]
    status_code: int = 200
    media_type: str = "application/octet-stream"
    headers: tuple[tuple[bytes, bytes], ...] = ()


@dataclass(frozen=True, slots=True)
class ServerSentEvent:
    """One Server-Sent Event frame emitted by ``SSEResponse``."""

    data: str
    event: str | None = None
    id: str | None = None

    def encode(self) -> bytes:
        """Encode this event into ``text/event-stream`` wire format."""
        lines: list[str] = []
        if self.id is not None:
            lines.append(f"id: {self.id}")
        if self.event is not None:
            lines.append(f"event: {self.event}")
        for part in self.data.splitlines() or [""]:
            lines.append(f"data: {part}")
        return ("\n".join(lines) + "\n\n").encode("utf-8")


def SSEResponse(
    events: AsyncIterator[ServerSentEvent],
    *,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> StreamingResponse:
    """Return an ``AsyncIterator[ServerSentEvent]`` as ``text/event-stream``."""

    async def _stream() -> AsyncIterator[bytes]:
        async for event in events:
            yield event.encode()

    return StreamingResponse(
        content=_stream(),
        status_code=status_code,
        media_type="text/event-stream; charset=utf-8",
        headers=((b"cache-control", b"no-cache"), *headers),
    )


def _json_default(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, Enum):
        return value.value
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return model_dump()
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable")


def FileResponse(
    path: str | Path,
    *,
    filename: str | None = None,
    media_type: str | None = None,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Read a local file and return an HTTP response with inferred MIME type.

    Args:
        path: Filesystem path to the file to serve.
        filename: Optional download filename for ``Content-Disposition: attachment``.
        media_type: Explicit MIME type override; inferred from path if omitted.
        status_code: HTTP status code (defaults to ``200``).
        headers: Additional response headers.

    Returns:
        An HTTP ``Response`` containing the file bytes and content headers.
    """
    resolved = Path(path)
    if not resolved.is_file():
        raise FileNotFoundError(f"File not found: {resolved}")
    guessed_type, _ = mimetypes.guess_type(str(resolved))
    resolved_type = media_type or guessed_type or "application/octet-stream"
    response_headers: list[tuple[bytes, bytes]] = [
        (b"content-type", resolved_type.encode("latin-1")),
    ]
    if filename is not None:
        safe_name = filename.replace('"', "")
        response_headers.append(
            (
                b"content-disposition",
                f'attachment; filename="{safe_name}"'.encode("latin-1"),
            )
        )
    response_headers.extend(headers)
    return Response(
        body=resolved.read_bytes(),
        status_code=status_code,
        headers=tuple(response_headers),
    )


__all__ = [
    "FileResponse",
    "JSONResponse",
    "RedirectResponse",
    "Response",
    "SSEResponse",
    "ServerSentEvent",
    "StreamingResponse",
    "TextResponse",
]
