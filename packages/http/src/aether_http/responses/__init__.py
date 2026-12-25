# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP response values and standard JSON/text response helpers."""

from __future__ import annotations

import html
import importlib
import json
import mimetypes
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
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
    range_header: str | None = None,
) -> Response:
    """Read a local file and return an HTTP response with optional ``Range`` support.

    Args:
        path: Filesystem path to the file to serve.
        filename: Optional download filename for ``Content-Disposition: attachment``.
        media_type: Explicit MIME type override; inferred from path if omitted.
        status_code: HTTP status code (defaults to ``200``).
        headers: Additional response headers.
        range_header: Optional ``Range: bytes=...`` header for ``206 Partial Content``.

    Returns:
        An HTTP ``Response`` containing the full or partial file bytes.
    """
    resolved = Path(path)
    if not resolved.is_file():
        raise FileNotFoundError(f"File not found: {resolved}")
    guessed_type, _ = mimetypes.guess_type(str(resolved))
    resolved_type = media_type or guessed_type or "application/octet-stream"
    extra_headers: list[tuple[bytes, bytes]] = []
    if filename is not None:
        safe_name = filename.replace('"', "")
        extra_headers.append(
            (
                b"content-disposition",
                f'attachment; filename="{safe_name}"'.encode("latin-1"),
            )
        )
    extra_headers.extend(headers)
    return build_file_bytes_response(
        resolved.read_bytes(),
        resolved_type,
        status_code=status_code,
        headers=tuple(extra_headers),
        range_header=range_header,
    )


def build_file_bytes_response(
    data: bytes,
    media_type: str,
    *,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
    range_header: str | None = None,
) -> Response:
    """Build a ``200``, ``206 Partial Content``, or ``416`` file byte response."""
    total = len(data)
    base_headers: list[tuple[bytes, bytes]] = [
        (b"content-type", media_type.encode("latin-1")),
        (b"accept-ranges", b"bytes"),
    ]
    if range_header:
        parsed = _parse_byte_range(range_header, total)
        if parsed is None:
            return Response(
                body=b"",
                status_code=416,
                headers=(
                    *base_headers,
                    (b"content-range", f"bytes */{total}".encode("latin-1")),
                    *headers,
                ),
            )
        start, end = parsed
        chunk = data[start : end + 1]
        return Response(
            body=chunk,
            status_code=206,
            headers=(
                *base_headers,
                (b"content-range", f"bytes {start}-{end}/{total}".encode("latin-1")),
                (b"content-length", str(len(chunk)).encode("latin-1")),
                *headers,
            ),
        )
    return Response(
        body=data,
        status_code=status_code,
        headers=(*base_headers, *headers),
    )


def _parse_byte_range(range_header: str, total: int) -> tuple[int, int] | None:
    cleaned = range_header.strip()
    if not cleaned.lower().startswith("bytes=") or total <= 0:
        return None
    spec = cleaned[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    start_str, end_str = spec.split("-", 1)
    try:
        if not start_str:
            suffix = int(end_str)
            if suffix <= 0:
                return None
            start = max(0, total - suffix)
            return start, total - 1
        start = int(start_str)
        end = int(end_str) if end_str else total - 1
    except ValueError:
        return None
    if start < 0 or start >= total or end < start:
        return None
    return start, min(end, total - 1)


def negotiate_media_type(
    accept_header: str | None,
    supported: Sequence[str] = (
        "application/json",
        "text/plain",
        "text/html",
        "application/xml",
    ),
) -> str | None:
    """Pick the highest-priority supported media type matching an ``Accept`` header."""
    if not supported:
        return None
    if not accept_header or accept_header.strip() in ("", "*/*"):
        return supported[0]

    candidates: list[tuple[float, int, str]] = []
    excluded: set[str] = set()
    for raw_item in accept_header.split(","):
        parts = [p.strip() for p in raw_item.split(";") if p.strip()]
        if not parts:
            continue
        media = parts[0].lower()
        q = 1.0
        for param in parts[1:]:
            if param.startswith("q="):
                try:
                    q = float(param[2:])
                except ValueError:
                    q = 0.0
        if q <= 0.0:
            excluded.add(media)
            continue
        specificity = 0 if media == "*/*" else 1 if media.endswith("/*") else 2
        candidates.append((q, specificity, media))

    def _is_excluded(option: str) -> bool:
        low = option.lower()
        if low in excluded or "*/*" in excluded:
            return True
        if "/" in low:
            prefix = f"{low.split('/', 1)[0]}/*"
            if prefix in excluded:
                return True
        return False

    allowed = [option for option in supported if not _is_excluded(option)]
    if not allowed:
        return None

    candidates.sort(key=lambda item: (-item[0], -item[1]))
    for _, _, media in candidates:
        if media == "*/*":
            return allowed[0]
        if media.endswith("/*"):
            prefix = media[:-1]
            for option in allowed:
                if option.lower().startswith(prefix):
                    return option
        for option in allowed:
            if option.lower() == media:
                return option
    return None


def negotiate_response(
    accept_header: str | None,
    content: object,
    *,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
    formatters: Mapping[str, Callable[[object], bytes]] | None = None,
) -> Response:
    """Serialize ``content`` per ``Accept`` header or return HTTP 406."""
    active_formatters: dict[str, Callable[[object], bytes]] = {
        "application/json": lambda val: encode_json_bytes(val),
        "text/plain": lambda val: str(val).encode("utf-8"),
        "text/html": lambda val: f"<pre>{html.escape(str(val))}</pre>".encode(),
        "application/xml": _encode_simple_xml,
    }
    if formatters:
        active_formatters.update(formatters)
    chosen = negotiate_media_type(accept_header, tuple(active_formatters.keys()))
    if chosen is None:
        return JSONResponse({"detail": "Not Acceptable"}, status_code=406)
    body = active_formatters[chosen](content)
    charset = (
        "; charset=utf-8"
        if chosen.startswith(("text/", "application/json", "application/xml"))
        else ""
    )
    return Response(
        body=body,
        status_code=status_code,
        headers=((b"content-type", f"{chosen}{charset}".encode("latin-1")), *headers),
    )


def _encode_simple_xml(value: object, root: str = "response") -> bytes:
    def _render(tag: str, item: object) -> str:
        safe_tag = (
            "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in tag)
            or "item"
        )
        if isinstance(item, Mapping):
            inner = "".join(_render(str(k), v) for k, v in item.items())
            return f"<{safe_tag}>{inner}</{safe_tag}>"
        if isinstance(item, (list, tuple)):
            inner = "".join(_render("item", v) for v in item)
            return f"<{safe_tag}>{inner}</{safe_tag}>"
        return f"<{safe_tag}>{html.escape(str(item))}</{safe_tag}>"

    return f'<?xml version="1.0" encoding="utf-8"?>{_render(root, value)}'.encode()


__all__ = [
    "FileResponse",
    "JSONResponse",
    "RedirectResponse",
    "Response",
    "SSEResponse",
    "ServerSentEvent",
    "StreamingResponse",
    "TextResponse",
    "build_file_bytes_response",
    "negotiate_media_type",
    "negotiate_response",
]
