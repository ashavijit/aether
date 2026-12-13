# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Nest-like component and feature-resource generators."""

from __future__ import annotations

from pathlib import Path

from aether_config import ProjectConfig

from aether_cli.commands.config_check import DEFAULT_CONFIG_FILE


def generate_component(
    kind: str,
    name: str,
    *,
    config_path: Path | None = None,
) -> int:
    """Generate a typed Python component or full Nest-like feature resource."""
    normalized = name.replace("-", "_").lower()
    if not normalized.isidentifier():
        raise ValueError("Component name must form a valid Python identifier")

    folder = _resolve_target_folder(config_path or Path(DEFAULT_CONFIG_FILE))
    if kind == "resource":
        return _generate_resource(folder, normalized)

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{normalized}_{kind}.py"
    if target.exists():
        raise ValueError(f"File already exists: {target}")

    class_name = _pascal_case(normalized) + kind.title()
    imports, declaration, members = _component_template(kind, normalized, class_name)
    _write_module_file(
        target,
        f"Generated {kind} for {normalized}.",
        imports,
        declaration,
        f"Implement {normalized} {kind} behavior.",
        members,
    )
    print(f"Created {target}")
    return 0


def _resolve_target_folder(config_path: Path) -> Path:
    if config_path.is_file():
        config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
        module_path, _, _ = config.application.partition(":")
        package_path, separator, _ = module_path.rpartition(".")
        if separator:
            return config_path.parent / Path(*package_path.split("."))
    return Path("src")


def _generate_resource(base_folder: Path, normalized: str) -> int:
    feature_dir = base_folder / normalized
    if feature_dir.exists():
        raise ValueError(f"Directory already exists: {feature_dir}")

    pascal = _pascal_case(normalized)
    feature_dir.mkdir(parents=True)
    (feature_dir / "dto").mkdir()
    (feature_dir / "entities").mkdir()

    package_prefix = _import_prefix(base_folder, normalized)
    init_header = "# Copyright (c) 2026 Aether contributors.\n# Version: 0.1.0\n"
    (feature_dir / "__init__.py").write_text(
        f'{init_header}"""Feature package for {normalized}."""\n',
        encoding="utf-8",
    )
    (feature_dir / "dto" / "__init__.py").write_text(
        f'{init_header}"""DTOs for {normalized}."""\n',
        encoding="utf-8",
    )
    (feature_dir / "entities" / "__init__.py").write_text(
        f'{init_header}"""Entities for {normalized}."""\n',
        encoding="utf-8",
    )

    entity_file = feature_dir / "entities" / f"{normalized}.py"
    entity_file.write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Entity model for {normalized}."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class {pascal}Entity:
    """Represent a {normalized} record."""

    id: int
    name: str
''',
        encoding="utf-8",
    )

    dto_file = feature_dir / "dto" / f"create_{normalized}_dto.py"
    dto_file.write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Create DTO for {normalized}."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Create{pascal}Dto:
    """Input payload for creating a {normalized} record."""

    name: str
''',
        encoding="utf-8",
    )

    service_file = feature_dir / f"{normalized}_service.py"
    service_file.write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Service for {normalized} operations."""

from __future__ import annotations

from aether import Injectable

from {package_prefix}.dto.create_{normalized}_dto import Create{pascal}Dto
from {package_prefix}.entities.{normalized} import {pascal}Entity


@Injectable()
class {pascal}Service:
    """Manage {normalized} state and business rules."""

    def __init__(self) -> None:
        """Initialize an in-memory store for {normalized}."""
        self._items: list[{pascal}Entity] = []

    async def list_all(self) -> list[{pascal}Entity]:
        """Return all {normalized} entities."""
        return list(self._items)

    async def create(self, payload: Create{pascal}Dto) -> {pascal}Entity:
        """Create and store a new {normalized} entity."""
        entity = {pascal}Entity(id=len(self._items) + 1, name=payload.name)
        self._items.append(entity)
        return entity
''',
        encoding="utf-8",
    )

    controller_file = feature_dir / f"{normalized}_controller.py"
    controller_file.write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP controller for {normalized}."""

from __future__ import annotations

from typing import Annotated

from aether_http import Body, Controller, Get, Post

from {package_prefix}.dto.create_{normalized}_dto import Create{pascal}Dto
from {package_prefix}.entities.{normalized} import {pascal}Entity
from {package_prefix}.{normalized}_service import {pascal}Service


@Controller("/{normalized}", tags=["{normalized}"])
class {pascal}Controller:
    """Expose HTTP endpoints for {normalized}."""

    def __init__(self, service: {pascal}Service) -> None:
        """Inject the {normalized} service."""
        self._service = service

    @Get("/")
    async def list_all(self) -> list[{pascal}Entity]:
        """List all {normalized} items."""
        return await self._service.list_all()

    @Post("/")
    async def create(
        self, payload: Annotated[Create{pascal}Dto, Body()]
    ) -> {pascal}Entity:
        """Create a {normalized} item."""
        return await self._service.create(payload)
''',
        encoding="utf-8",
    )

    module_file = feature_dir / f"{normalized}_module.py"
    module_file.write_text(
        f'''# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Feature module for {normalized}."""

from __future__ import annotations

from aether import Module

from {package_prefix}.{normalized}_controller import {pascal}Controller
from {package_prefix}.{normalized}_service import {pascal}Service


@Module(
    controllers=[{pascal}Controller],
    providers=[{pascal}Service],
    exports=[{pascal}Service],
)
class {pascal}Module:
    """Encapsulate {normalized} controllers and providers."""
''',
        encoding="utf-8",
    )
    print(f"Created {feature_dir}")
    return 0


def _import_prefix(base_folder: Path, normalized: str) -> str:
    package_parts = [part for part in base_folder.parts if part not in {".", "src"}]
    if package_parts:
        return f"{package_parts[-1]}.{normalized}"
    return normalized


def _pascal_case(name: str) -> str:
    return "".join(part.title() for part in name.split("_"))


def _component_template(
    kind: str,
    normalized: str,
    class_name: str,
) -> tuple[str, str, str]:
    if kind == "module":
        return (
            "from aether import Module",
            f"@Module()\nclass {class_name}:",
            "",
        )
    if kind == "service":
        return (
            "from aether import Injectable",
            f"@Injectable()\nclass {class_name}:",
            "",
        )
    if kind == "controller":
        return (
            "from aether_http import Controller, Get",
            f'@Controller("/{normalized}")\nclass {class_name}:',
            (
                '    @Get("/")\n'
                "    async def list_items(self) -> list[object]:\n"
                '        """Return controller items."""\n'
                "        return []"
            ),
        )
    if kind == "guard":
        return (
            "from aether import Injectable\nfrom aether_http import Request",
            f"@Injectable()\nclass {class_name}:",
            (
                "    async def can_activate(self, request: Request) -> bool:\n"
                '        """Return whether the request is authorized to proceed."""\n'
                "        return True"
            ),
        )
    if kind == "interceptor":
        return (
            "from collections.abc import Awaitable, Callable\n"
            "from aether import Injectable\n"
            "from aether_http import Request",
            f"@Injectable()\nclass {class_name}:",
            (
                "    async def intercept(\n"
                "        self,\n"
                "        request: Request,\n"
                "        next_handler: Callable[[], Awaitable[object]],\n"
                "    ) -> object:\n"
                '        """Wrap route handler execution."""\n'
                "        return await next_handler()"
            ),
        )
    if kind == "filter":
        return (
            "from aether import Injectable\n"
            "from aether_http import (\n"
            "    Catch,\n"
            "    HTTPException,\n"
            "    JSONResponse,\n"
            "    Request,\n"
            "    Response,\n"
            ")",
            f"@Injectable()\n@Catch(HTTPException)\nclass {class_name}:",
            (
                "    async def catch(\n"
                "        self, error: HTTPException, request: Request\n"
                "    ) -> Response:\n"
                '        """Convert matched exceptions into an HTTP response."""\n'
                "        return JSONResponse(\n"
                '            {"error": error.detail},\n'
                "            status_code=error.status_code,\n"
                "        )"
            ),
        )
    if kind == "pipe":
        return (
            "from aether import Injectable\nfrom aether_http import ArgumentMetadata",
            f"@Injectable()\nclass {class_name}:",
            (
                "    def transform(\n"
                "        self, value: object, metadata: ArgumentMetadata\n"
                "    ) -> object:\n"
                '        """Validate or transform one bound parameter."""\n'
                "        return value"
            ),
        )
    if kind == "gateway":
        return (
            "from aether_http import (\n"
            "    SubscribeMessage,\n"
            "    WebSocketGateway,\n"
            "    WebSocketSession,\n"
            ")",
            f'@WebSocketGateway("/ws/{normalized}")\nclass {class_name}:',
            (
                '    @SubscribeMessage("ping")\n'
                "    async def on_ping(\n"
                "        self, session: WebSocketSession, data: object\n"
                "    ) -> dict[str, object]:\n"
                '        """Handle incoming ping frames."""\n'
                '        return {"event": "pong", "data": data}'
            ),
        )
    return (
        "from collections.abc import Awaitable, Callable\n"
        "from aether_http import Middleware",
        f"@Middleware()\nclass {class_name}:",
        (
            "    async def handle(\n"
            "        self,\n"
            "        request: object,\n"
            "        next_handler: Callable[[], Awaitable[object]],\n"
            "    ) -> object:\n"
            '        """Process one request and call the next handler."""\n'
            "        return await next_handler()"
        ),
    )


def _write_module_file(
    target: Path,
    module_doc: str,
    imports: str,
    declaration: str,
    class_doc: str,
    members: str,
) -> None:
    body_lines = [
        "# Copyright (c) 2026 Aether contributors.",
        "# Version: 0.1.0",
        f'"""{module_doc}"""',
        "",
        "from __future__ import annotations",
        "",
        imports,
        "",
        "",
        declaration,
        f'    """{class_doc}"""',
    ]
    if members:
        body_lines.append(members)
    target.write_text("\n".join(body_lines) + "\n", encoding="utf-8")


__all__ = ["generate_component"]
