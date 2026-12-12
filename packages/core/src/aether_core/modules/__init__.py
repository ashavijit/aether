# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from dataclasses import dataclass

from aether_core.exceptions import ModuleDefinitionError
from aether_core.metadata import module_metadata
from aether_di import ModuleSpec


@dataclass(frozen=True, slots=True)
class ModuleGraph:
    """Dependency-first module order and its DI-facing declarations."""

    root: type
    modules: tuple[type, ...]
    di_modules: tuple[ModuleSpec, ...]


def build_module_graph(root_module: type) -> ModuleGraph:
    """Discover imported modules and return a dependency-first graph.

    Raises:
        ModuleDefinitionError: If a module is undeclared or imports form a cycle.
    """
    if not isinstance(root_module, type):
        raise ModuleDefinitionError("The root module must be a class decorated with @Module")

    ordered: list[type] = []
    visiting: list[type] = []
    visited: set[type] = set()

    def visit(module_class: type) -> None:
        if module_class in visiting:
            cycle_start = visiting.index(module_class)
            cycle = [*visiting[cycle_start:], module_class]
            names = " -> ".join(item.__qualname__ for item in cycle)
            raise ModuleDefinitionError(f"Module import cycle detected: {names}")
        if module_class in visited:
            return

        metadata = module_metadata(module_class)
        visiting.append(module_class)
        for imported_module in metadata.imports:
            if not isinstance(imported_module, type):
                raise ModuleDefinitionError(
                    f"{module_class.__qualname__} imports non-class "
                    f"{imported_module!r}"
                )
            visit(imported_module)
        visiting.pop()
        visited.add(module_class)
        ordered.append(module_class)

    visit(root_module)
    specs = tuple(
        ModuleSpec(
            module=module_class,
            imports=module_metadata(module_class).imports,
            providers=(
                *module_metadata(module_class).providers,
                *module_metadata(module_class).controllers,
            ),
            exports=module_metadata(module_class).exports,
            global_module=module_metadata(module_class).global_module,
        )
        for module_class in ordered
    )
    return ModuleGraph(root=root_module, modules=tuple(ordered), di_modules=specs)


__all__ = ["ModuleGraph", "build_module_graph"]
