# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Compile controller declarations into a deterministic route table."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, get_args, get_origin, get_type_hints

from aether_core import Application, ModuleGraph
from aether_core.metadata import ModuleMetadata, module_metadata

from aether_http.background import BackgroundTasks
from aether_http.context import CustomParamMarker
from aether_http.controllers import ApiProperty, ControllerMetadata, RouteMetadata
from aether_http.depends import DependsMarker
from aether_http.exceptions import HTTPException
from aether_http.requests import (
    Body,
    Cookies,
    FileField,
    Form,
    Header,
    Param,
    Query,
    Request,
    UploadedFile,
)


class ParameterSource(StrEnum):
    """Source used to resolve one controller method parameter."""

    PATH = "path"
    QUERY = "query"
    HEADER = "header"
    COOKIE = "cookie"
    BODY = "body"
    FORM = "form"
    FILE = "file"
    REQUEST = "request"
    CUSTOM = "custom"
    DEPENDS = "depends"
    BACKGROUND_TASKS = "background_tasks"


@dataclass(frozen=True, slots=True)
class ParameterPlan:
    """Bootstrap-compiled binding for a controller parameter."""

    name: str
    source: ParameterSource
    annotation: object
    source_name: str
    required: bool
    default: object = inspect.Parameter.empty
    custom_marker: CustomParamMarker | None = None
    depends_marker: DependsMarker | None = None


@dataclass(frozen=True, slots=True)
class Route:
    """Compiled HTTP route with controller and request-binding metadata."""

    method: str
    path: str
    pattern: re.Pattern[str]
    path_parameter_names: tuple[str, ...]
    module: type
    controller: type
    handler_name: str
    handler_function: Callable[..., object]
    response_annotation: object
    parameters: tuple[ParameterPlan, ...]
    tags: tuple[str, ...]
    guards: tuple[type, ...]
    interceptors: tuple[type, ...]
    filters: tuple[type, ...]
    security: tuple[str, ...]
    metadata: RouteMetadata
    pipes: tuple[object, ...] = ()
    response_headers: tuple[tuple[bytes, bytes], ...] = ()
    versions: tuple[str, ...] = ()
    is_coroutine: bool = False


class _TrieNode:
    """Segment trie node for fast dynamic route resolution."""

    __slots__ = ("methods", "param_child", "param_name", "static_children")

    def __init__(self) -> None:
        self.static_children: dict[str, _TrieNode] = {}
        self.param_name: str | None = None
        self.param_child: _TrieNode | None = None
        self.methods: dict[str, Route] = {}


_EMPTY_PARAMS: dict[str, str] = {}


class Router:
    """Match HTTP paths against routes compiled from imported modules."""

    def __init__(self, routes: Sequence[Route]) -> None:
        """Create a route table and reject duplicate method/path pairs."""
        route_keys: set[tuple[str, str]] = set()
        for route in routes:
            key = (route.method, route.path)
            if key in route_keys:
                raise ValueError(f"Duplicate HTTP route {route.method} {route.path}")
            route_keys.add(key)
        self.routes = tuple(
            sorted(
                routes,
                key=lambda item: (-_static_segment_count(item.path), item.path),
            )
        )
        self._static_routes: dict[str, dict[str, Route]] = {}
        self._root = _TrieNode()
        for route in self.routes:
            if not route.path_parameter_names:
                bucket = self._static_routes.setdefault(route.path, {})
                bucket[route.method] = route
                if route.path != "/":
                    self._static_routes.setdefault(f"{route.path}/", {})[
                        route.method
                    ] = route
            node = self._root
            segments = route.path.strip("/").split("/") if route.path != "/" else []
            for segment in segments:
                if segment.startswith("{") and segment.endswith("}"):
                    param_name = segment[1:-1]
                    if node.param_child is None:
                        node.param_child = _TrieNode()
                        node.param_name = param_name
                    node = node.param_child
                else:
                    node = node.static_children.setdefault(segment, _TrieNode())
            node.methods[route.method] = route

    @classmethod
    def from_application(
        cls,
        application: Application,
        *,
        prefix: str = "",
        version_prefix: str = "",
    ) -> Router:
        """Compile route declarations from the application's module graph."""
        return cls.from_graph(
            application.graph, prefix=prefix, version_prefix=version_prefix
        )

    @classmethod
    def from_graph(
        cls,
        graph: ModuleGraph,
        *,
        prefix: str = "",
        version_prefix: str = "",
    ) -> Router:
        """Compile route declarations from a ``ModuleGraph``."""
        return cls._compile(
            graph.modules,
            graph.metadata_for,
            prefix=prefix,
            version_prefix=version_prefix,
        )

    @classmethod
    def from_modules(
        cls,
        modules: Sequence[type],
        *,
        prefix: str = "",
        version_prefix: str = "",
    ) -> Router:
        """Compile route declarations from an already discovered module graph."""
        return cls._compile(
            modules,
            module_metadata,
            prefix=prefix,
            version_prefix=version_prefix,
        )

    @classmethod
    def _compile(
        cls,
        modules: Sequence[type],
        metadata_lookup: Callable[[type], ModuleMetadata],
        *,
        prefix: str = "",
        version_prefix: str = "",
    ) -> Router:
        routes: list[Route] = []
        for module in modules:
            metadata = metadata_lookup(module)
            for controller in metadata.controllers:
                if getattr(controller, "__aether_ws_gateway__", None) is not None:
                    continue
                controller_metadata = getattr(controller, "__aether_controller__", None)
                if not isinstance(controller_metadata, ControllerMetadata):
                    raise ValueError(
                        f"Controller {controller.__qualname__} needs @Controller"
                    )
                class_guards = tuple(getattr(controller, "__aether_guards__", ()))
                class_interceptors = tuple(
                    getattr(controller, "__aether_interceptors__", ())
                )
                class_filters = tuple(getattr(controller, "__aether_filters__", ()))
                class_pipes = tuple(getattr(controller, "__aether_pipes__", ()))
                class_security = tuple(getattr(controller, "__aether_security__", ()))
                class_tags = tuple(getattr(controller, "__aether_tags__", ()))
                class_versions = tuple(getattr(controller, "__aether_version__", ()))
                for handler_name, function in inspect.getmembers(
                    controller, predicate=inspect.isfunction
                ):
                    route_metadata = getattr(function, "__aether_route__", None)
                    if not isinstance(route_metadata, RouteMetadata):
                        continue
                    method_versions: tuple[str, ...] = tuple(
                        str(v) for v in getattr(function, "__aether_version__", ())
                    )
                    effective_versions: tuple[str, ...] = (
                        method_versions or class_versions
                    )
                    parameters = _compile_parameters(
                        function,
                        _compile_path(
                            _join_path(
                                _join_path(prefix, controller_metadata.prefix),
                                route_metadata.path,
                            )
                        )[1],
                    )
                    return_annotation = _handler_return_annotation(function)
                    version_entries: tuple[tuple[str, tuple[str, ...]], ...]
                    if version_prefix and effective_versions:
                        clean_ver_prefix = version_prefix.strip("/")
                        version_entries = tuple(
                            (
                                _join_path(prefix, f"{clean_ver_prefix}{ver}"),
                                (ver,),
                            )
                            for ver in effective_versions
                        )
                    else:
                        version_entries = ((prefix, effective_versions),)
                    for base_prefix, route_versions in version_entries:
                        full_path = _join_path(
                            _join_path(base_prefix, controller_metadata.prefix),
                            route_metadata.path,
                        )
                        pattern, path_names = _compile_path(full_path)
                        routes.append(
                            Route(
                                method=route_metadata.method,
                                path=full_path,
                                pattern=pattern,
                                path_parameter_names=path_names,
                                module=module,
                                controller=controller,
                                handler_name=handler_name,
                                handler_function=function,
                                response_annotation=return_annotation,
                                parameters=parameters,
                                tags=tuple(
                                    dict.fromkeys(
                                        (
                                            *controller_metadata.tags,
                                            *class_tags,
                                            *tuple(
                                                getattr(function, "__aether_tags__", ())
                                            ),
                                        )
                                    )
                                ),
                                guards=(
                                    *class_guards,
                                    *tuple(getattr(function, "__aether_guards__", ())),
                                ),
                                interceptors=(
                                    *class_interceptors,
                                    *tuple(
                                        getattr(function, "__aether_interceptors__", ())
                                    ),
                                ),
                                filters=(
                                    *class_filters,
                                    *tuple(getattr(function, "__aether_filters__", ())),
                                ),
                                security=(
                                    *class_security,
                                    *tuple(
                                        getattr(function, "__aether_security__", ())
                                    ),
                                ),
                                metadata=route_metadata,
                                pipes=(
                                    *class_pipes,
                                    *tuple(getattr(function, "__aether_pipes__", ())),
                                ),
                                response_headers=tuple(
                                    getattr(function, "__aether_response_headers__", ())
                                ),
                                versions=route_versions,
                                is_coroutine=inspect.iscoroutinefunction(function),
                            )
                        )
        return cls(routes)

    def match(self, method: str, path: str) -> tuple[Route, dict[str, str]]:
        """Return the matching route and path values or raise 404/405."""
        method = method.upper()
        static_bucket = self._static_routes.get(path)
        if static_bucket is not None:
            matched = static_bucket.get(method) or (
                static_bucket.get("GET") if method == "HEAD" else None
            )
            if matched is not None:
                return matched, _EMPTY_PARAMS

        segments = path.strip("/").split("/") if path != "/" else []
        node = self._root
        param_values: list[str] = []
        for segment in segments:
            child = node.static_children.get(segment)
            if child is not None:
                node = child
            elif node.param_child is not None:
                param_values.append(segment)
                node = node.param_child
            else:
                if static_bucket:
                    allowed = sorted(static_bucket)
                    raise HTTPException(
                        405, f"Method not allowed; allowed: {', '.join(allowed)}"
                    )
                raise HTTPException(404, "Not Found")

        matched_dynamic = node.methods.get(method) or (
            node.methods.get("GET") if method == "HEAD" else None
        )
        if matched_dynamic is not None:
            params = (
                dict(
                    zip(matched_dynamic.path_parameter_names, param_values, strict=True)
                )
                if param_values
                else _EMPTY_PARAMS
            )
            return matched_dynamic, params
        if node.methods or static_bucket:
            allowed_set = set(node.methods)
            if static_bucket:
                allowed_set.update(static_bucket)
            allowed = sorted(allowed_set)
            raise HTTPException(
                405, f"Method not allowed; allowed: {', '.join(allowed)}"
            )
        raise HTTPException(404, "Not Found")


def _compile_parameters(
    function: Callable[..., object],
    path_parameter_names: tuple[str, ...],
) -> tuple[ParameterPlan, ...]:
    try:
        signature = inspect.signature(function)
        hints = get_type_hints(function, include_extras=True)
    except (TypeError, ValueError, NameError) as error:
        raise ValueError(
            f"Cannot inspect controller handler {function.__qualname__}: {error}"
        ) from error

    plans: list[ParameterPlan] = []
    for parameter in signature.parameters.values():
        if parameter.name in {"self", "cls"}:
            continue
        if parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            raise ValueError(
                f"Variadic parameter {parameter.name!r} is not supported in "
                f"{function.__qualname__}"
            )
        annotation = hints.get(parameter.name, parameter.annotation)
        if annotation is inspect.Parameter.empty:
            raise ValueError(
                f"Parameter {function.__qualname__}.{parameter.name} needs a type "
                "annotation"
            )
        base_type, marker = _annotation_marker(annotation)
        if marker is None and isinstance(parameter.default, DependsMarker):
            marker = parameter.default
        if base_type is Request:
            source, source_name = ParameterSource.REQUEST, parameter.name
        elif base_type is BackgroundTasks:
            source, source_name = ParameterSource.BACKGROUND_TASKS, parameter.name
        elif isinstance(marker, DependsMarker):
            source, source_name = ParameterSource.DEPENDS, parameter.name
        elif isinstance(marker, Param):
            source = ParameterSource.PATH
            source_name = marker.name or parameter.name
        elif isinstance(marker, Query):
            source = ParameterSource.QUERY
            source_name = marker.name or parameter.name
        elif isinstance(marker, Header):
            source = ParameterSource.HEADER
            source_name = (marker.name or parameter.name).lower().replace("_", "-")
        elif isinstance(marker, Cookies):
            source = ParameterSource.COOKIE
            source_name = marker.name or parameter.name
        elif isinstance(marker, Body):
            source, source_name = ParameterSource.BODY, parameter.name
        elif isinstance(marker, Form):
            source = ParameterSource.FORM
            source_name = marker.name or ""
        elif isinstance(marker, FileField) or base_type is UploadedFile:
            source = ParameterSource.FILE
            source_name = (
                marker.name if isinstance(marker, FileField) and marker.name else ""
            )
        elif isinstance(marker, CustomParamMarker):
            source = ParameterSource.CUSTOM
            source_name = parameter.name
        elif parameter.name in path_parameter_names:
            source, source_name = ParameterSource.PATH, parameter.name
        else:
            source, source_name = ParameterSource.QUERY, parameter.name

        if source is ParameterSource.PATH and source_name not in path_parameter_names:
            raise ValueError(
                f"Path parameter {source_name!r} is not declared in route "
                f"{function.__qualname__}"
            )
        plans.append(
            ParameterPlan(
                name=parameter.name,
                source=source,
                annotation=base_type,
                source_name=source_name,
                required=parameter.default is inspect.Parameter.empty,
                default=parameter.default,
                custom_marker=(
                    marker if isinstance(marker, CustomParamMarker) else None
                ),
                depends_marker=(marker if isinstance(marker, DependsMarker) else None),
            )
        )
    return tuple(plans)


def _handler_return_annotation(function: Callable[..., object]) -> object:
    try:
        return get_type_hints(function, include_extras=True).get(
            "return", inspect.signature(function).return_annotation
        )
    except (TypeError, ValueError, NameError) as error:
        raise ValueError(
            f"Cannot inspect return annotation for {function.__qualname__}: {error}"
        ) from error


def _annotation_marker(annotation: object) -> tuple[object, object | None]:
    if get_origin(annotation) is Annotated:
        base_type, *metadata = get_args(annotation)
        found_marker: object | None = None
        kept_extras: list[object] = []
        for marker in metadata:
            if found_marker is None and isinstance(
                marker,
                (
                    Param,
                    Query,
                    Header,
                    Cookies,
                    Body,
                    Form,
                    FileField,
                    DependsMarker,
                    CustomParamMarker,
                ),
            ):
                found_marker = marker
            elif isinstance(marker, ApiProperty) or type(marker).__name__ == "Field":
                kept_extras.append(marker)
        if kept_extras:
            preserved = Annotated[tuple([base_type, *kept_extras])]  # type: ignore[valid-type]
            return preserved, found_marker
        return base_type, found_marker
    return annotation, None


def _compile_path(path: str) -> tuple[re.Pattern[str], tuple[str, ...]]:
    names: list[str] = []
    segments = path.strip("/").split("/") if path != "/" else []
    pattern_segments: list[str] = []
    for segment in segments:
        if segment.startswith("{") and segment.endswith("}"):
            name = segment[1:-1]
            if not name.isidentifier() or name in names:
                raise ValueError(f"Invalid or repeated path parameter {name!r}")
            names.append(name)
            pattern_segments.append(f"(?P<{name}>[^/]+)")
        elif "{" in segment or "}" in segment:
            raise ValueError(
                f"Path parameters must occupy a complete segment: {segment}"
            )
        else:
            pattern_segments.append(re.escape(segment))
    pattern_path = "/" + "/".join(pattern_segments) if pattern_segments else "/"
    return re.compile(f"{pattern_path}/?"), tuple(names)


def _join_path(prefix: str, path: str) -> str:
    combined = "/".join(part.strip("/") for part in (prefix, path) if part.strip("/"))
    return f"/{combined}" if combined else "/"


def _static_segment_count(path: str) -> int:
    return sum("{" not in segment for segment in path.split("/") if segment)


__all__ = ["ParameterPlan", "ParameterSource", "Route", "Router"]
