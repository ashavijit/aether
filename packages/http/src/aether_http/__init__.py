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
    ResponseHeader,
    UseFilters,
    UseGuards,
    UseInterceptors,
    UsePipes,
    Version,
)
from aether_http.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    HTTPException,
    InternalServerErrorException,
    NotFoundException,
    RequestTimeoutException,
    RequestValidationError,
    TooManyRequestsException,
    UnauthorizedException,
)
from aether_http.filters import ExceptionFilter
from aether_http.guards import Guard
from aether_http.health import (
    DiskHealthIndicator,
    HealthCheckService,
    HealthIndicator,
    MemoryHealthIndicator,
)
from aether_http.interceptors import (
    CacheInterceptor,
    CacheTTL,
    Interceptor,
    TimeoutInterceptor,
)
from aether_http.middleware import (
    CompressionMiddleware,
    CORSMiddleware,
    ETagMiddleware,
    HTTPMiddleware,
    LoggingMiddleware,
    RequestIdMiddleware,
    StaticFilesMiddleware,
)
from aether_http.openapi import OpenAPIConfig
from aether_http.pipes import (
    ArgumentMetadata,
    DefaultValuePipe,
    LowercasePipe,
    ParseBoolPipe,
    ParseIntPipe,
    PipeTransform,
    TrimPipe,
    ValidationPipe,
)
from aether_http.rate_limit import RateLimitConfig, RateLimitGuard
from aether_http.requests import Body, Cookies, Form, Header, Param, Query, Request
from aether_http.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    ServerSentEvent,
    SSEResponse,
    StreamingResponse,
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
    "CacheInterceptor",
    "CacheTTL",
    "Catch",
    "CompressionMiddleware",
    "ConflictException",
    "Controller",
    "Cookies",
    "DefaultValuePipe",
    "Delete",
    "DiskHealthIndicator",
    "ETagMiddleware",
    "ExceptionFilter",
    "ExecutionContext",
    "FileResponse",
    "ForbiddenException",
    "Form",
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
    "LoggingMiddleware",
    "LowercasePipe",
    "MemoryHealthIndicator",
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
    "RateLimitConfig",
    "RateLimitGuard",
    "RedirectResponse",
    "Request",
    "RequestIdMiddleware",
    "RequestTimeoutException",
    "RequestValidationError",
    "Response",
    "ResponseHeader",
    "SSEResponse",
    "ServerSentEvent",
    "StaticFilesMiddleware",
    "StreamingResponse",
    "SubscribeMessage",
    "TextResponse",
    "TimeoutInterceptor",
    "TooManyRequestsException",
    "TrimPipe",
    "UnauthorizedException",
    "UseFilters",
    "UseGuards",
    "UseInterceptors",
    "UsePipes",
    "ValidationPipe",
    "Version",
    "WebSocketGateway",
    "WebSocketSession",
]
