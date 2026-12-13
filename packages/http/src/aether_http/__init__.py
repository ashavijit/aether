# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Optional HTTP integration package for Aether."""

from __future__ import annotations

__version__ = "0.1.0"

from aether_http.asgi import ASGIAdapter, ASGIApplication
from aether_http.context import ExecutionContext, HttpArgumentsHost
from aether_http.controllers import (
    ApiBearerAuth,
    ApiResponse,
    Catch,
    Controller,
    Delete,
    Get,
    HttpCode,
    Middleware,
    Patch,
    Post,
    Put,
    UseFilters,
    UseGuards,
    UseInterceptors,
    UsePipes,
)
from aether_http.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    HTTPException,
    InternalServerErrorException,
    NotFoundException,
    RequestValidationError,
    UnauthorizedException,
)
from aether_http.filters import ExceptionFilter
from aether_http.guards import Guard
from aether_http.health import HealthCheckService, HealthIndicator
from aether_http.interceptors import Interceptor
from aether_http.middleware import CORSMiddleware, HTTPMiddleware
from aether_http.openapi import OpenAPIConfig
from aether_http.pipes import (
    ArgumentMetadata,
    DefaultValuePipe,
    ParseBoolPipe,
    ParseIntPipe,
    PipeTransform,
    ValidationPipe,
)
from aether_http.requests import Body, Header, Param, Query, Request
from aether_http.responses import (
    JSONResponse,
    RedirectResponse,
    Response,
    TextResponse,
)
from aether_http.websockets import (
    SubscribeMessage,
    WebSocketGateway,
    WebSocketSession,
)

__all__ = [
    "__version__",
    "ASGIAdapter",
    "ASGIApplication",
    "ApiBearerAuth",
    "ApiResponse",
    "ArgumentMetadata",
    "BadRequestException",
    "Body",
    "CORSMiddleware",
    "Catch",
    "ConflictException",
    "Controller",
    "DefaultValuePipe",
    "Delete",
    "ExceptionFilter",
    "ExecutionContext",
    "ForbiddenException",
    "Get",
    "Guard",
    "HTTPException",
    "HTTPMiddleware",
    "Header",
    "HealthCheckService",
    "HealthIndicator",
    "HttpArgumentsHost",
    "HttpCode",
    "Interceptor",
    "InternalServerErrorException",
    "JSONResponse",
    "Middleware",
    "NotFoundException",
    "OpenAPIConfig",
    "Param",
    "ParseBoolPipe",
    "ParseIntPipe",
    "Patch",
    "PipeTransform",
    "Post",
    "Put",
    "Query",
    "RedirectResponse",
    "Request",
    "RequestValidationError",
    "Response",
    "SubscribeMessage",
    "TextResponse",
    "UnauthorizedException",
    "UseFilters",
    "UseGuards",
    "UseInterceptors",
    "UsePipes",
    "ValidationPipe",
    "WebSocketGateway",
    "WebSocketSession",
]
