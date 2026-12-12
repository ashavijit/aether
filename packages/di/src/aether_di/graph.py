# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Hashable

from aether_di.exceptions import (
    DuplicateProviderError,
    ModuleVisibilityError,
    ProviderNotFoundError,
)
from aether_di.providers import Provider, as_provider


@dataclass(frozen=True, slots=True)
class ModuleSpec:
    """DI view of a module compiled by the core package."""

    module: type
    imports: tuple[type, ...]
    providers: tuple[object, ...]
    exports: tuple[object, ...]
    global_module: bool = False


@dataclass(frozen=True, slots=True)
class Binding:
    """A normalized provider declaration and its owning module."""

    module: type
    provider: Provider

    @property
    def token(self) -> Hashable:
        """Return the provider token represented by this binding."""
        return self.provider.provide  # type: ignore[return-value]


class ProviderGraph:
    """Validates providers and resolves module-scoped token visibility."""

    def __init__(
        self,
        root_module: type,
        modules: tuple[ModuleSpec, ...],
        overrides: Mapping[tuple[type | None, object], Provider] | None = None,
    ) -> None:
        """Build provider bindings and apply module-scoped test overrides."""
        self.root_module = root_module
        self.modules = {spec.module: spec for spec in modules}
        self.bindings: dict[type, dict[Hashable, Binding]] = {}
        pending_overrides: dict[tuple[type, object], Provider] = {}
        for (target_module, token), provider in (overrides or {}).items():
            if target_module is not None:
                pending_overrides[(target_module, token)] = provider
                continue
            matches = [
                spec.module
                for spec in modules
                if any(as_provider(item).provide == token for item in spec.providers)
            ]
            if len(matches) != 1:
                raise ProviderNotFoundError(
                    f"Override for {token!r} matches {len(matches)} providers; "
                    "specify the owning module when the token is ambiguous"
                )
            pending_overrides[(matches[0], token)] = provider

        for spec in modules:
            module_bindings: dict[Hashable, Binding] = {}
            for declaration in spec.providers:
                provider = as_provider(declaration)
                token = provider.provide
                override = pending_overrides.pop((spec.module, token), None)
                if override is not None:
                    if override.provide != token:
                        raise ValueError(
                            f"Override token {override.provide!r} does not match "
                            f"target {token!r}"
                        )
                    provider = override
                if token in module_bindings:
                    raise DuplicateProviderError(
                        f"Module {spec.module.__qualname__} declares token "
                        f"{token!r} more than once"
                    )
                module_bindings[token] = Binding(spec.module, provider)
            self.bindings[spec.module] = module_bindings

        if pending_overrides:
            targets = ", ".join(repr(token) for _, token in pending_overrides)
            raise ProviderNotFoundError(
                f"Cannot override unknown provider token(s): {targets}"
            )

        self._validate_exports()

    def _validate_exports(self) -> None:
        for spec in self.modules.values():
            for token in spec.exports:
                try:
                    self.lookup(token, spec.module)
                except ProviderNotFoundError as error:
                    raise ProviderNotFoundError(
                        f"Module {spec.module.__qualname__} exports unknown token "
                        f"{token!r}"
                    ) from error

    def lookup(self, token: object, from_module: type) -> Binding:
        """Find a provider visible locally or through a direct module import."""
        return self._lookup(token, from_module, set())

    def _lookup(
        self,
        token: object,
        from_module: type,
        visited: set[tuple[type, object]],
    ) -> Binding:
        try:
            hash(token)
        except TypeError as error:
            raise ProviderNotFoundError(f"Unhashable provider token {token!r}") from error

        marker = (from_module, token)
        if marker in visited:
            raise ProviderNotFoundError(f"Token {token!r} is not visible")
        visited.add(marker)

        if from_module not in self.modules:
            raise ProviderNotFoundError(
                f"Module {from_module.__qualname__} is not in this application"
            )

        local = self.bindings[from_module].get(token)
        if local is not None:
            return local

        spec = self.modules[from_module]
        matches: list[Binding] = []
        for imported_module in spec.imports:
            imported_spec = self.modules[imported_module]
            if token in imported_spec.exports:
                matches.append(self._lookup(token, imported_module, visited.copy()))

        for global_spec in self.modules.values():
            if global_spec.global_module and token in global_spec.exports:
                matches.append(
                    self._lookup(token, global_spec.module, visited.copy())
                )

        unique_matches = {id(binding): binding for binding in matches}
        if len(unique_matches) == 1:
            return next(iter(unique_matches.values()))
        if len(unique_matches) > 1:
            names = ", ".join(
                binding.module.__qualname__
                for binding in unique_matches.values()
            )
            raise ProviderNotFoundError(
                f"Token {token!r} is exported by multiple imported modules: {names}"
            )

        private_match = any(
            token in self.bindings[imported_module]
            for imported_module in spec.imports
        )
        if private_match:
            raise ModuleVisibilityError(
                f"Token {token!r} exists in an imported module but is not exported "
                f"to {from_module.__qualname__}"
            )
        raise ProviderNotFoundError(
            f"No provider for token {token!r} is visible from "
            f"{from_module.__qualname__}"
        )

    def bindings_in_order(self) -> tuple[Binding, ...]:
        """Return bindings in dependency-first module and declaration order."""
        return tuple(
            binding
            for module in self.modules
            for binding in self.bindings[module].values()
        )
