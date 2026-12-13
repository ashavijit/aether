# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""OpenAPI schema generation and Swagger/ReDoc document pages."""

from __future__ import annotations

import dataclasses
import enum
import html
import types
from collections.abc import Callable
from dataclasses import MISSING, dataclass
from typing import Annotated, Union, get_args, get_origin, get_type_hints

from aether_http.controllers import ApiParameterDoc, ApiProperty, ResponseMetadata
from aether_http.responses import Response
from aether_http.routing import ParameterPlan, ParameterSource, Route


@dataclass(frozen=True, slots=True)
class OpenAPIConfig:
    """Title, version, and descriptive metadata for the generated API schema."""

    title: str
    version: str
    description: str = ""
    summary: str | None = None


class OpenAPIGenerator:
    """Create OpenAPI 3.1 documents from compiled controller routes."""

    def __init__(self, routes: tuple[Route, ...], config: OpenAPIConfig) -> None:
        """Prepare schema generation for routes and application metadata."""
        self.routes = routes
        self.config = config
        self._schemas: dict[str, dict[str, object]] = {}

    def document(self) -> dict[str, object]:
        """Return an OpenAPI 3.1 document with routes and component schemas."""
        paths: dict[str, dict[str, object]] = {}
        for route in self.routes:
            if getattr(route.handler_function, "__aether_api_exclude__", False):
                continue
            operations = paths.setdefault(route.path, {})
            operations[route.method.lower()] = self._operation(route)

        info: dict[str, object] = {
            "title": self.config.title,
            "version": self.config.version,
        }
        if self.config.summary:
            info["summary"] = self.config.summary
        if self.config.description:
            info["description"] = self.config.description
        document: dict[str, object] = {
            "openapi": "3.1.0",
            "info": info,
            "paths": paths,
        }
        components: dict[str, object] = {}
        if self._schemas:
            components["schemas"] = self._schemas
        security_names = {
            security_name for route in self.routes for security_name in route.security
        }
        if security_names:
            components["securitySchemes"] = {
                name: {"type": "http", "scheme": "bearer"}
                for name in sorted(security_names)
            }
        if components:
            document["components"] = components
        return document

    def _operation(self, route: Route) -> dict[str, object]:
        operation_id = route.metadata.operation_id or (
            f"{route.controller.__name__}_{route.handler_name}"
        )
        summary = route.metadata.summary or _first_doc_line(route.handler_function)
        operation: dict[str, object] = {"operationId": operation_id}
        if summary:
            operation["summary"] = summary
        if getattr(route.handler_function, "__aether_deprecated__", False):
            operation["deprecated"] = True
        if route.tags:
            operation["tags"] = list(route.tags)
        if route.security:
            operation["security"] = [{name: []} for name in route.security]

        parameters: list[dict[str, object]] = []
        body_plan: ParameterPlan | None = None
        for plan in route.parameters:
            if plan.source is ParameterSource.BODY:
                if body_plan is not None:
                    raise ValueError(
                        f"{route.controller.__qualname__}.{route.handler_name} "
                        "declares multiple body parameters"
                    )
                body_plan = plan
            elif plan.source in {
                ParameterSource.PATH,
                ParameterSource.QUERY,
                ParameterSource.HEADER,
            }:
                parameter: dict[str, object] = {
                    "name": plan.source_name,
                    "in": plan.source.value,
                    "required": plan.source is ParameterSource.PATH or plan.required,
                    "schema": self.schema(plan.annotation),
                }
                parameters.append(parameter)
        extra_params = getattr(route.handler_function, "__aether_api_params__", ())
        for doc in extra_params:
            if isinstance(doc, ApiParameterDoc):
                entry: dict[str, object] = {
                    "name": doc.name,
                    "in": doc.location,
                    "required": doc.required,
                    "schema": {"type": doc.schema_type},
                }
                if doc.description:
                    entry["description"] = doc.description
                parameters.append(entry)
        if parameters:
            operation["parameters"] = parameters

        if body_plan is not None:
            operation["requestBody"] = {
                "required": body_plan.required,
                "content": {
                    "application/json": {"schema": self.schema(body_plan.annotation)}
                },
            }

        responses: dict[str, object] = {}
        response_metadata = tuple(
            getattr(route.handler_function, "__aether_responses__", ())
        )
        if not response_metadata:
            response_metadata = route.metadata.responses
        documented_statuses: set[int] = set()
        for response in response_metadata:
            if not isinstance(response, ResponseMetadata):
                continue
            responses[str(response.status_code)] = self._response_schema(
                response.description, response.model
            )
            documented_statuses.add(response.status_code)

        if route.metadata.status_code not in documented_statuses:
            responses[str(route.metadata.status_code)] = self._response_schema(
                "Successful Response",
                route.response_annotation,
                no_content=route.metadata.status_code == 204,
            )
        if any(plan.source is ParameterSource.BODY for plan in route.parameters):
            responses.setdefault(
                "400", self._response_schema("Malformed request body", dict[str, str])
            )
        if route.guards:
            responses.setdefault(
                "403", self._response_schema("Forbidden", dict[str, str])
            )
        if route.parameters:
            responses.setdefault(
                "422", self._response_schema("Request validation error", dict[str, str])
            )
        responses.setdefault(
            "500", self._response_schema("Internal Server Error", dict[str, str])
        )
        operation["responses"] = responses
        return operation

    def _response_schema(
        self,
        description: str,
        model: object | None,
        *,
        no_content: bool = False,
    ) -> dict[str, object]:
        response: dict[str, object] = {"description": description}
        if no_content or model is None or model in (None, type(None), Response):
            return response
        response["content"] = {"application/json": {"schema": self.schema(model)}}
        return response

    def schema(self, annotation: object) -> dict[str, object]:
        """Convert supported Python annotations to JSON Schema fragments."""
        if annotation is object:
            return {}
        if annotation is None or annotation is type(None):
            return {"type": "null"}
        if annotation is str:
            return {"type": "string"}
        if annotation is bool:
            return {"type": "boolean"}
        if annotation is int:
            return {"type": "integer"}
        if annotation is float:
            return {"type": "number"}

        origin = get_origin(annotation)
        arguments = get_args(annotation)
        if origin is Annotated and arguments:
            prop_schema = self.schema(arguments[0])
            for meta in arguments[1:]:
                if isinstance(meta, ApiProperty):
                    if meta.description:
                        prop_schema["description"] = meta.description
                    if meta.example is not None:
                        prop_schema["example"] = meta.example
                    if meta.deprecated:
                        prop_schema["deprecated"] = True
            return prop_schema
        if origin in (list, tuple, set, frozenset):
            item_type: object = arguments[0] if arguments else object
            return {"type": "array", "items": self.schema(item_type)}
        if origin is dict:
            value_type: object = arguments[1] if len(arguments) > 1 else object
            return {"type": "object", "additionalProperties": self.schema(value_type)}
        if origin in (Union, types.UnionType):
            non_null = [item for item in arguments if item is not type(None)]
            if len(non_null) == 1 and len(non_null) != len(arguments):
                return {"anyOf": [self.schema(non_null[0]), {"type": "null"}]}
            return {"anyOf": [self.schema(item) for item in arguments]}

        if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
            return {
                "type": "string",
                "enum": [item.value for item in annotation],
            }
        if isinstance(annotation, type) and dataclasses.is_dataclass(annotation):
            return self._dataclass_schema(annotation)
        if isinstance(annotation, type):
            json_schema = getattr(annotation, "model_json_schema", None)
            if callable(json_schema):
                generated = json_schema()
                if isinstance(generated, dict):
                    return dict(generated)
        return {}

    def _dataclass_schema(self, model: type[object]) -> dict[str, object]:
        if not dataclasses.is_dataclass(model):
            raise TypeError(f"{model.__qualname__} must be a dataclass")
        name = model.__name__
        if name in self._schemas:
            return {"$ref": f"#/components/schemas/{name}"}

        self._schemas[name] = {}
        properties: dict[str, object] = {}
        required: list[str] = []
        try:
            hints = get_type_hints(model, include_extras=True)
        except (AttributeError, NameError, TypeError):
            hints = {}
        for field in dataclasses.fields(model):
            annotation = hints.get(field.name, object)
            properties[field.name] = self.schema(annotation)
            if field.default is MISSING and field.default_factory is MISSING:
                required.append(field.name)

        schema: dict[str, object] = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        self._schemas[name] = schema
        return {"$ref": f"#/components/schemas/{name}"}


def swagger_ui_html(openapi_url: str, title: str) -> bytes:
    """Return a Swagger UI page loading the generated OpenAPI document."""
    safe_title = html.escape(title)
    safe_url = html.escape(openapi_url, quote=True)
    page = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{safe_title} — API docs</title>
    <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5.18.2/swagger-ui.css">
  </head>
  <body>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5.18.2/swagger-ui-bundle.js"></script>
    <script>SwaggerUIBundle({{ url: '{safe_url}', dom_id: '#swagger-ui' }});</script>
  </body>
</html>"""
    return page.encode("utf-8")


def redoc_html(openapi_url: str, title: str) -> bytes:
    """Return a ReDoc page loading the generated OpenAPI document."""
    safe_title = html.escape(title)
    safe_url = html.escape(openapi_url, quote=True)
    page = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{safe_title} — ReDoc</title>
  </head>
  <body>
    <redoc spec-url="{safe_url}"></redoc>
    <script src="https://cdn.jsdelivr.net/npm/redoc@2.1.5/bundles/redoc.standalone.js"></script>
  </body>
</html>"""
    return page.encode("utf-8")


def _first_doc_line(function: Callable[..., object]) -> str | None:
    docstring = function.__doc__
    if not docstring:
        return None
    return docstring.strip().splitlines()[0]


__all__ = ["OpenAPIConfig", "OpenAPIGenerator", "redoc_html", "swagger_ui_html"]
