# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from aether_di import ForwardRef, ModuleSpec

from aether_core.exceptions import ModuleDefinitionError
from aether_core.metadata import DynamicModule, ModuleMetadata, module_metadata


@dataclass(frozen=True, slots=True)
class ModuleGraph:
    """Dependency-first module order and its DI-facing declarations."""

    root: type
    modules: tuple[type, ...]
    di_modules: tuple[ModuleSpec, ...]
    metadata_by_module: Mapping[type, ModuleMetadata] = field(default_factory=dict)

    def metadata_for(self, module_class: type) -> ModuleMetadata:
        """Return effective metadata for ``module_class`` including dynamic merges."""
        return self.metadata_by_module.get(module_class) or module_metadata(
            module_class
        )


def build_module_graph(root_module: type) -> ModuleGraph:
    """Discover imported modules and return a dependency-first graph.

    Raises:
        ModuleDefinitionError: If a module is undeclared or imports form a cycle.
    """
    if not isinstance(root_module, type):
        raise ModuleDefinitionError(
            "The root module must be a class decorated with @Module"
        )

    ordered: list[type] = []
    visiting: list[type] = []
    visited: set[type] = set()
    effective_metadata: dict[type, ModuleMetadata] = {}

    def visit(entry: object) -> type | None:
        is_forward = False
        if isinstance(entry, ForwardRef):
            is_forward = True
            entry = entry.resolve()
        if isinstance(entry, DynamicModule):
            module_class = entry.module
            base = module_metadata(module_class)
            merged = ModuleMetadata(
                imports=(*base.imports, *entry.imports),
                controllers=(*base.controllers, *entry.controllers),
                providers=(*base.providers, *entry.providers),
                exports=(*base.exports, *entry.exports),
                global_module=base.global_module or entry.global_module,
            )
        elif isinstance(entry, type):
            module_class = entry
            merged = module_metadata(module_class)
        else:
            raise ModuleDefinitionError(f"Imported non-module entry {entry!r}")

        if module_class in visiting:
            if is_forward:
                return module_class
            cycle_start = visiting.index(module_class)
            cycle = [*visiting[cycle_start:], module_class]
            names = " -> ".join(item.__qualname__ for item in cycle)
            raise ModuleDefinitionError(f"Module import cycle detected: {names}")

        if module_class in visited:
            if isinstance(entry, DynamicModule):
                prior = effective_metadata[module_class]
                effective_metadata[module_class] = ModuleMetadata(
                    imports=(*prior.imports, *entry.imports),
                    controllers=(*prior.controllers, *entry.controllers),
                    providers=(*prior.providers, *entry.providers),
                    exports=(*prior.exports, *entry.exports),
                    global_module=prior.global_module or entry.global_module,
                )
            return module_class

        effective_metadata[module_class] = merged
        visiting.append(module_class)
        resolved_imports: list[type] = []
        for imported_entry in merged.imports:
            resolved = visit(imported_entry)
            if resolved is not None and resolved is not module_class:
                resolved_imports.append(resolved)
        visiting.pop()
        visited.add(module_class)
        ordered.append(module_class)
        effective_metadata[module_class] = ModuleMetadata(
            imports=tuple(resolved_imports),
            controllers=merged.controllers,
            providers=merged.providers,
            exports=merged.exports,
            global_module=merged.global_module,
        )
        return module_class

    visit(root_module)
    specs = tuple(
        ModuleSpec(
            module=module_class,
            imports=tuple(
                item.module if isinstance(item, DynamicModule) else item
                for item in effective_metadata[module_class].imports
                if not isinstance(item, ForwardRef)
            ),
            providers=(
                *effective_metadata[module_class].providers,
                *effective_metadata[module_class].controllers,
            ),
            exports=effective_metadata[module_class].exports,
            global_module=effective_metadata[module_class].global_module,
        )
        for module_class in ordered
    )
    return ModuleGraph(
        root=root_module,
        modules=tuple(ordered),
        di_modules=specs,
        metadata_by_module=effective_metadata,
    )


__all__ = ["ModuleGraph", "build_module_graph"]
