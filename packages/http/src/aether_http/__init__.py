# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Optional HTTP integration package for Aether."""

__version__ = "0.1.0"

from aether_http.asgi import ASGIAdapter, ASGIApplication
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
)
from aether_http.exceptions import HTTPException, RequestValidationError
from aether_http.filters import ExceptionFilter
from aether_http.guards import Guard
from aether_http.interceptors import Interceptor
from aether_http.middleware import HTTPMiddleware
from aether_http.openapi import OpenAPIConfig
from aether_http.requests import Body, Header, Param, Query, Request
from aether_http.responses import JSONResponse, Response, TextResponse

__all__ = ["__version__", "ASGIAdapter", "ASGIApplication"]
__all__ += [
    "ApiResponse",
    "ApiBearerAuth",
    "Body",
    "Catch",
    "Controller",
    "Delete",
    "ExceptionFilter",
    "Get",
    "Guard",
    "HTTPException",
    "HTTPMiddleware",
    "Header",
    "HttpCode",
    "Interceptor",
    "JSONResponse",
    "Middleware",
    "OpenAPIConfig",
    "Param",
    "Patch",
    "Post",
    "Put",
    "Query",
    "Request",
    "RequestValidationError",
    "Response",
    "TextResponse",
    "UseFilters",
    "UseGuards",
    "UseInterceptors",
]
