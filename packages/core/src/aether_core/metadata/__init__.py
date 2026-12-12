# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from aether_core.exceptions import ModuleDefinitionError

T = TypeVar("T", bound=type)


@dataclass(frozen=True, slots=True)
class ModuleMetadata:
    """Immutable declarations used to compose one application module."""

    imports: tuple[type, ...] = ()
    controllers: tuple[type, ...] = ()
    providers: tuple[object, ...] = ()
    exports: tuple[object, ...] = ()
    global_module: bool = False


_METADATA_ATTRIBUTE = "__aether_module__"
_GLOBAL_ATTRIBUTE = "__aether_global__"


def Global() -> Callable[[T], T]:
    """Mark a module class as globally visible without constructing providers."""

    def decorate(module_class: T) -> T:
        if not isinstance(module_class, type):
            raise ModuleDefinitionError("@Global can only decorate a class")
        setattr(module_class, _GLOBAL_ATTRIBUTE, True)
        metadata = getattr(module_class, _METADATA_ATTRIBUTE, None)
        if isinstance(metadata, ModuleMetadata) and not metadata.global_module:
            setattr(
                module_class,
                _METADATA_ATTRIBUTE,
                ModuleMetadata(
                    imports=metadata.imports,
                    controllers=metadata.controllers,
                    providers=metadata.providers,
                    exports=metadata.exports,
                    global_module=True,
                ),
            )
        return module_class

    return decorate


def Module(
    *,
    imports: Sequence[type] = (),
    controllers: Sequence[type] = (),
    providers: Sequence[object] = (),
    exports: Sequence[object] = (),
    global_module: bool = False,
) -> Callable[[T], T]:
    """Declare module composition metadata without constructing providers."""
    metadata = ModuleMetadata(
        imports=tuple(imports),
        controllers=tuple(controllers),
        providers=tuple(providers),
        exports=tuple(exports),
        global_module=global_module,
    )

    def decorate(module_class: T) -> T:
        if not isinstance(module_class, type):
            raise ModuleDefinitionError("@Module can only decorate a class")
        is_global = metadata.global_module or bool(
            getattr(module_class, _GLOBAL_ATTRIBUTE, False)
        )
        effective = (
            ModuleMetadata(
                imports=metadata.imports,
                controllers=metadata.controllers,
                providers=metadata.providers,
                exports=metadata.exports,
                global_module=True,
            )
            if is_global and not metadata.global_module
            else metadata
        )
        setattr(module_class, _METADATA_ATTRIBUTE, effective)
        return module_class

    return decorate


def module_metadata(module_class: type) -> ModuleMetadata:
    """Return a class's module declaration or raise for an undecorated class."""
    metadata = getattr(module_class, _METADATA_ATTRIBUTE, None)
    if not isinstance(metadata, ModuleMetadata):
        raise ModuleDefinitionError(
            f"{module_class.__qualname__} is missing the @Module declaration"
        )
    return metadata


__all__ = ["Global", "Module", "ModuleMetadata", "module_metadata"]
