# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Per-route ``Depends()`` resolution with sync/async ``yield`` cleanup."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Annotated, Protocol, get_args, get_origin, get_type_hints

from aether_http.requests import Cookies, Header, Param, Query, Request


@dataclass(frozen=True, slots=True)
class DependsMarker:
    """Parameter marker declaring a per-route callable dependency."""

    dependency: Callable[..., object]
    use_cache: bool = True


def Depends(
    dependency: Callable[..., object], *, use_cache: bool = True
) -> DependsMarker:
    """Declare a per-route callable dependency with optional ``yield`` cleanup.

    Args:
        dependency: Sync/async callable or sync/async generator yielding one value.
        use_cache: Reuse the resolved value within the same HTTP request.

    Returns:
        A ``DependsMarker`` recognized by ``Annotated[T, Depends(...)]`` or defaults.
    """
    return DependsMarker(dependency=dependency, use_cache=use_cache)


def extract_depends_marker(annotation: object, default: object) -> DependsMarker | None:
    """Return a ``DependsMarker`` from ``Annotated`` metadata or parameter default."""
    if isinstance(default, DependsMarker):
        return default
    origin = get_origin(annotation)
    args = get_args(annotation)
    while origin is Annotated and args:
        for meta in args[1:]:
            if isinstance(meta, DependsMarker):
                return meta
        annotation = args[0]
        origin = get_origin(annotation)
        args = get_args(annotation)
    return None


async def resolve_dependency(
    marker: DependsMarker,
    *,
    request: Request,
    path_params: dict[str, str],
    stack: AsyncExitStack,
    cache: dict[Callable[..., object], object],
    container_resolver: Callable[[object], Awaitable[object]] | None = None,
) -> object:
    """Resolve ``marker.dependency`` recursively and register ``yield`` teardown."""
    if marker.use_cache and marker.dependency in cache:
        return cache[marker.dependency]

    kwargs = await _bind_dependency_kwargs(
        marker.dependency,
        request=request,
        path_params=path_params,
        stack=stack,
        cache=cache,
        container_resolver=container_resolver,
    )
    result = marker.dependency(**kwargs)

    if inspect.isasyncgen(result):
        value = await _enter_async_generator(result, stack)
    elif inspect.isgenerator(result):
        value = _enter_sync_generator(result, stack)
    elif inspect.isawaitable(result):
        value = await result
    else:
        value = result

    if marker.use_cache:
        cache[marker.dependency] = value
    return value


async def _bind_dependency_kwargs(
    dependency: Callable[..., object],
    *,
    request: Request,
    path_params: dict[str, str],
    stack: AsyncExitStack,
    cache: dict[Callable[..., object], object],
    container_resolver: Callable[[object], Awaitable[object]] | None,
) -> dict[str, object]:
    target_fn: object = (
        dependency
        if inspect.isfunction(dependency) or inspect.ismethod(dependency)
        else type(dependency).__call__
    )
    signature = inspect.signature(dependency)
    try:
        hints = get_type_hints(target_fn, include_extras=True)
    except (AttributeError, NameError, TypeError):
        hints = {}

    kwargs: dict[str, object] = {}
    for param_name, param in signature.parameters.items():
        if param.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        annotation = hints.get(param_name, param.annotation)
        nested = extract_depends_marker(annotation, param.default)
        if nested is not None:
            kwargs[param_name] = await resolve_dependency(
                nested,
                request=request,
                path_params=path_params,
                stack=stack,
                cache=cache,
                container_resolver=container_resolver,
            )
            continue

        base_type = _unwrap_annotated(annotation)
        if base_type is Request:
            kwargs[param_name] = request
            continue

        bound = _extract_request_param(
            param_name, annotation, param.default, request, path_params
        )
        if bound is not _UNBOUND:
            kwargs[param_name] = bound
            continue

        if container_resolver is not None and base_type not in (
            inspect.Parameter.empty,
            object,
            str,
            int,
            float,
            bool,
        ):
            try:
                kwargs[param_name] = await container_resolver(base_type)
                continue
            except Exception:
                pass

        if param.default is not inspect.Parameter.empty:
            kwargs[param_name] = param.default
    return kwargs


_UNBOUND = object()


def _unwrap_annotated(annotation: object) -> object:
    origin = get_origin(annotation)
    args = get_args(annotation)
    while origin is Annotated and args:
        annotation = args[0]
        origin = get_origin(annotation)
        args = get_args(annotation)
    return annotation


def _extract_request_param(
    param_name: str,
    annotation: object,
    default: object,
    request: Request,
    path_params: dict[str, str],
) -> object:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is not Annotated or not args:
        return _UNBOUND
    for meta in args[1:]:
        if isinstance(meta, Param):
            key = meta.name or param_name
            return path_params.get(
                key, default if default is not inspect.Parameter.empty else _UNBOUND
            )
        if isinstance(meta, Query):
            key = meta.name or param_name
            if key in request.query_params:
                return request.query_params[key]
            return None if default is inspect.Parameter.empty else default
        if isinstance(meta, Header):
            key = (meta.name or param_name).lower().replace("_", "-")
            if key in request.headers:
                return request.headers[key]
            return None if default is inspect.Parameter.empty else default
        if isinstance(meta, Cookies):
            key = meta.name or param_name
            if key in request.cookies:
                return request.cookies[key]
            return None if default is inspect.Parameter.empty else default
    return _UNBOUND


class _AsyncGenProto(Protocol):
    def __anext__(self) -> Awaitable[object]: ...
    def aclose(self) -> Awaitable[None]: ...


class _SyncGenProto(Protocol):
    def __next__(self) -> object: ...
    def close(self) -> None: ...


async def _enter_async_generator(gen: _AsyncGenProto, stack: AsyncExitStack) -> object:
    value = await gen.__anext__()

    async def _close() -> None:
        try:
            await gen.__anext__()
        except StopAsyncIteration:
            pass
        finally:
            await gen.aclose()

    stack.push_async_callback(_close)
    return value


def _enter_sync_generator(gen: _SyncGenProto, stack: AsyncExitStack) -> object:
    value = next(gen)

    def _close() -> None:
        try:
            next(gen, None)
        finally:
            gen.close()

    stack.callback(_close)
    return value


__all__ = ["Depends", "DependsMarker", "extract_depends_marker", "resolve_dependency"]
