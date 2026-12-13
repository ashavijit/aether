# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import contextvars
import inspect
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from typing import (
    Annotated,
    TypeVar,
    get_args,
    get_origin,
    get_type_hints,
    overload,
)

from aether_di.exceptions import (
    CircularDependencyError,
    ContainerClosedError,
    DependencyError,
    ProviderNotFoundError,
    ScopeError,
)
from aether_di.graph import Binding, ModuleSpec, ProviderGraph
from aether_di.providers import _MISSING, Provider, Scope, provider_scope
from aether_di.tokens import ForwardRef, Inject, Optional, Token

T = TypeVar("T")
_BindingKey = tuple[type, object]


@dataclass(slots=True)
class _RequestScope:
    instances: dict[_BindingKey, object] = field(default_factory=dict)
    locks: dict[_BindingKey, asyncio.Lock] = field(default_factory=dict)
    exit_stack: AsyncExitStack = field(default_factory=AsyncExitStack)


class Container:
    """A module-aware async dependency container."""

    def __init__(
        self,
        root_module: type,
        modules: Sequence[ModuleSpec],
        *,
        overrides: Mapping[tuple[type | None, object], Provider] | None = None,
    ) -> None:
        """Create a container from validated module declarations."""
        self.root_module = root_module
        self.graph = ProviderGraph(root_module, tuple(modules), overrides)
        self._singletons: dict[_BindingKey, object] = {}
        self._creation_order: list[tuple[Binding, object]] = []
        self._singleton_locks: dict[_BindingKey, asyncio.Lock] = {}
        self._exit_stack = AsyncExitStack()
        self._request_scope: contextvars.ContextVar[_RequestScope | None] = (
            contextvars.ContextVar("aether_request_scope", default=None)
        )
        self._closed = False

    async def validate(self) -> None:
        """Validate visible dependencies, cycles, and captive request scopes."""
        for binding in self.graph.bindings_in_order():
            await self._validate_binding(binding, [])

    async def _validate_binding(
        self,
        binding: Binding,
        path: list[Binding],
    ) -> None:
        key = _key(binding)
        path_keys = [_key(item) for item in path]
        if key in path_keys:
            cycle = path[path_keys.index(key) :] + [binding]
            raise CircularDependencyError(_format_path(cycle))

        next_path = [*path, binding]
        for token, is_optional in self._dependency_specs(binding.provider):
            try:
                dependency = self._lookup_dependency(binding.module, token, next_path)
            except ProviderNotFoundError:
                if is_optional:
                    continue
                raise
            if provider_scope(dependency.provider) is Scope.REQUEST and any(
                provider_scope(parent.provider) is Scope.SINGLETON
                for parent in next_path
            ):
                raise ScopeError(
                    "A singleton dependency path cannot retain a request-scoped "
                    f"provider: {_format_path([*next_path, dependency])}"
                )
            await self._validate_binding(dependency, next_path)

    @overload
    async def resolve(self, token: type[T]) -> T:
        """Resolve a class provider from the root module's visibility context."""

    @overload
    async def resolve(self, token: Token[T]) -> T:
        """Resolve a typed ``Token`` from the root module's visibility context."""

    @overload
    async def resolve(self, token: object) -> object:
        """Resolve an arbitrary token from the root module's visibility context."""

    async def resolve(self, token: object) -> object:
        """Resolve a token from the root module's visibility context."""
        return await self.resolve_in_module(token, self.root_module)

    @overload
    async def resolve_in_module(self, token: type[T], module: type) -> T:
        """Resolve a class provider as though requested by ``module``."""

    @overload
    async def resolve_in_module(self, token: Token[T], module: type) -> T:
        """Resolve a typed ``Token`` as though requested by ``module``."""

    @overload
    async def resolve_in_module(self, token: object, module: type) -> object:
        """Resolve an arbitrary token as though requested by ``module``."""

    async def resolve_in_module(self, token: object, module: type) -> object:
        """Resolve a token as though requested by the given module."""
        self._ensure_open()
        binding = self.graph.lookup(token, module)
        return await self._resolve_binding(binding, [])

    def resolve_in_module_sync(self, token: object, module: type) -> object:
        """Synchronously return an already-initialized singleton in ``module``."""
        self._ensure_open()
        binding = self.graph.lookup(token, module)
        key = _key(binding)
        if key in self._singletons:
            return self._singletons[key]
        raise ScopeError(
            f"Provider {token!r} is not an initialized singleton for sync resolution"
        )

    async def initialize_singletons(self) -> None:
        """Eagerly construct singleton providers in module declaration order."""
        self._ensure_open()
        for binding in self.graph.bindings_in_order():
            if provider_scope(binding.provider) is Scope.SINGLETON:
                await self._resolve_binding(binding, [])

    @property
    def created_singletons(self) -> tuple[tuple[Binding, object], ...]:
        """Return constructed singleton instances in creation order."""
        return tuple(self._creation_order)

    @asynccontextmanager
    async def request_context(self) -> AsyncIterator[None]:
        """Create a cache and cleanup stack scoped to one request/task context."""
        self._ensure_open()
        scope = _RequestScope()
        context_token = self._request_scope.set(scope)
        try:
            yield
        finally:
            self._request_scope.reset(context_token)
            await scope.exit_stack.aclose()

    async def close(self) -> None:
        """Dispose singleton resources in reverse construction order."""
        if self._closed:
            return
        self._closed = True
        await self._exit_stack.aclose()
        self._singletons.clear()
        self._creation_order.clear()

    async def _resolve_binding(
        self,
        binding: Binding,
        path: list[Binding],
    ) -> object:
        key = _key(binding)
        path_keys = [_key(item) for item in path]
        if key in path_keys:
            cycle = path[path_keys.index(key) :] + [binding]
            raise CircularDependencyError(_format_path(cycle))

        provider = binding.provider
        if provider.use_existing is not _MISSING:
            target = self._lookup_dependency(
                binding.module, provider.use_existing, [*path, binding]
            )
            return await self._resolve_binding(target, [*path, binding])
        if provider.use_value is not _MISSING:
            return provider.use_value

        scope = provider_scope(provider)
        if scope is Scope.SINGLETON:
            if key in self._singletons:
                return self._singletons[key]
            lock = self._singleton_locks.setdefault(key, asyncio.Lock())
            async with lock:
                if key not in self._singletons:
                    instance = await self._create(binding, [*path, binding])
                    self._singletons[key] = instance
                    self._creation_order.append((binding, instance))
                    await _register_cleanup(self._exit_stack, instance)
            return self._singletons[key]

        if scope is Scope.REQUEST:
            request_scope = self._request_scope.get()
            if request_scope is None:
                raise ScopeError(
                    f"Provider {provider.provide!r} is request-scoped; "
                    "resolve it inside `async with container.request_context()`"
                )
            if key in request_scope.instances:
                return request_scope.instances[key]
            lock = request_scope.locks.setdefault(key, asyncio.Lock())
            async with lock:
                if key not in request_scope.instances:
                    instance = await self._create(binding, [*path, binding])
                    request_scope.instances[key] = instance
                    await _register_cleanup(request_scope.exit_stack, instance)
            return request_scope.instances[key]

        instance = await self._create(binding, [*path, binding])
        await _register_cleanup(self._current_exit_stack([*path, binding]), instance)
        return instance

    async def _create(self, binding: Binding, path: list[Binding]) -> object:
        provider = binding.provider
        if provider.use_class is not None:
            return await self._construct_class(provider.use_class, binding, path)
        if provider.use_factory is not None:
            dependencies = [
                await self._resolve_dependency(binding.module, token, path)
                for token in provider.inject
            ]
            result = provider.use_factory(*dependencies)
            if inspect.isawaitable(result):
                return await result
            return result
        raise DependencyError(
            f"Provider {provider.provide!r} has no constructible source"
        )

    async def _construct_class(
        self,
        provider_class: type[object],
        binding: Binding,
        path: list[Binding],
    ) -> object:
        try:
            signature, hints = _constructor_info(provider_class)
        except (TypeError, ValueError, NameError) as error:
            raise DependencyError(
                f"Cannot inspect constructor for {provider_class.__qualname__}: {error}"
            ) from error

        positional_only: list[object] = []
        keyword_arguments: dict[str, object] = {}
        for parameter in signature.parameters.values():
            if parameter.name == "self" or parameter.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            annotation = hints.get(parameter.name, parameter.annotation)
            if annotation is inspect.Parameter.empty:
                if parameter.default is not inspect.Parameter.empty:
                    continue
                raise DependencyError(
                    f"Constructor parameter {provider_class.__qualname__}."
                    f"{parameter.name} needs a type annotation"
                )

            token, is_optional = _injection_spec(annotation)
            try:
                value = await self._resolve_dependency(binding.module, token, path)
            except ProviderNotFoundError:
                if not is_optional:
                    raise
                value = (
                    parameter.default
                    if parameter.default is not inspect.Parameter.empty
                    else None
                )
            if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
                positional_only.append(value)
            else:
                keyword_arguments[parameter.name] = value

        try:
            return provider_class(*positional_only, **keyword_arguments)
        except TypeError as error:
            raise DependencyError(
                f"Could not construct {provider_class.__qualname__}: {error}"
            ) from error

    async def _resolve_dependency(
        self,
        module: type,
        token: object,
        path: list[Binding],
    ) -> object:
        binding = self._lookup_dependency(module, token, path)
        if provider_scope(binding.provider) is Scope.REQUEST and any(
            provider_scope(parent.provider) is Scope.SINGLETON for parent in path
        ):
            raise ScopeError(
                "A singleton dependency path cannot retain request-scoped provider "
                f"{token!r}: {_format_path([*path, binding])}"
            )
        return await self._resolve_binding(binding, path)

    def _lookup_dependency(
        self,
        module: type,
        token: object,
        path: Sequence[Binding] = (),
    ) -> Binding:
        try:
            return self.graph.lookup(token, module)
        except ProviderNotFoundError as error:
            path_text = _format_path(path)
            detail = f" Dependency path: {path_text}." if path_text else ""
            raise type(error)(f"{error}{detail}") from error

    def _dependency_specs(self, provider: Provider) -> tuple[tuple[object, bool], ...]:
        if provider.use_existing is not _MISSING:
            return ((provider.use_existing, False),)
        if provider.use_class is None:
            return (
                tuple((token, False) for token in provider.inject)
                if provider.use_factory is not None
                else ()
            )

        try:
            signature, hints = _constructor_info(provider.use_class)
        except (TypeError, ValueError, NameError) as error:
            raise DependencyError(
                f"Cannot inspect constructor for {provider.use_class.__qualname__}: "
                f"{error}"
            ) from error

        specs: list[tuple[object, bool]] = []
        for parameter in signature.parameters.values():
            if parameter.name == "self" or parameter.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            annotation = hints.get(parameter.name, parameter.annotation)
            if annotation is inspect.Parameter.empty:
                if parameter.default is not inspect.Parameter.empty:
                    continue
                raise DependencyError(
                    f"Constructor parameter {provider.use_class.__qualname__}."
                    f"{parameter.name} needs a type annotation"
                )
            specs.append(_injection_spec(annotation))
        return tuple(specs)

    def _current_exit_stack(self, path: Sequence[Binding]) -> AsyncExitStack:
        if any(provider_scope(binding.provider) is Scope.SINGLETON for binding in path):
            return self._exit_stack
        scope = self._request_scope.get()
        return scope.exit_stack if scope is not None else self._exit_stack

    def _ensure_open(self) -> None:
        if self._closed:
            raise ContainerClosedError("Container is closed")


def _key(binding: Binding) -> _BindingKey:
    return binding.module, binding.token


def _constructor_info(
    provider_class: type[object],
) -> tuple[inspect.Signature, dict[str, object]]:
    constructor = provider_class.__init__
    if constructor is object.__init__:
        return inspect.Signature(), {}
    signature = inspect.signature(constructor)
    hints = get_type_hints(constructor, include_extras=True)
    return signature, hints


def _format_path(path: Sequence[Binding]) -> str:
    return " -> ".join(
        f"{binding.module.__qualname__}[{binding.token!r}]" for binding in path
    )


def _injection_spec(annotation: object) -> tuple[object, bool]:
    is_optional = False
    target = annotation
    if get_origin(annotation) is Annotated:
        base_type, *metadata = get_args(annotation)
        target = base_type
        for marker in metadata:
            if isinstance(marker, Inject):
                target = marker.token
            elif isinstance(marker, Optional):
                is_optional = True
    if isinstance(target, ForwardRef):
        target = target.resolve()
    return target, is_optional


async def _register_cleanup(stack: AsyncExitStack, instance: object) -> None:
    async_close = getattr(instance, "aclose", None)
    if callable(async_close):

        async def close_async() -> None:
            result = async_close()
            if inspect.isawaitable(result):
                await result

        stack.push_async_callback(close_async)
        return
    close = getattr(instance, "close", None)
    if callable(close):

        async def close_sync_or_async() -> None:
            result = close()
            if inspect.isawaitable(result):
                await result

        stack.push_async_callback(close_sync_or_async)
