# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Stdlib HS256 JWT tokens, scrypt password hashing, and ``JwtAuthGuard``."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeVar

from aether_http.context import ExecutionContext
from aether_http.exceptions import UnauthorizedException
from aether_http.requests import Request

Decorated = TypeVar("Decorated", bound=object)
_IS_PUBLIC_ATTR = "__aether_is_public__"
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def _b64url_encode(data: bytes) -> str:
    """Encode raw bytes using unpadded URL-safe Base64."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    """Decode unpadded URL-safe Base64 text into bytes."""
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))


def Public() -> Callable[[Decorated], Decorated]:
    """Mark a controller class or route handler as exempt from ``JwtAuthGuard``."""

    def decorate(target: Decorated) -> Decorated:
        setattr(target, _IS_PUBLIC_ATTR, True)
        return target

    return decorate


def is_public(target: object) -> bool:
    """Return ``True`` when ``target`` is decorated with ``@Public()``."""
    return bool(getattr(target, _IS_PUBLIC_ATTR, False))


def hash_password(password: str, *, salt_bytes: int = 16) -> str:
    """Hash a plaintext password using stdlib ``hashlib.scrypt`` with a random salt."""
    if not password:
        raise ValueError("Password must not be empty")
    if salt_bytes < 8:
        raise ValueError("salt_bytes must be at least 8")
    salt = secrets.token_bytes(salt_bytes)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}$"
        f"{_b64url_encode(salt)}${_b64url_encode(derived)}"
    )


def verify_password(password: str, encoded: str) -> bool:
    """Verify a plaintext password against a hash produced by ``hash_password``."""
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n_val = int(parts[1])
        r_val = int(parts[2])
        p_val = int(parts[3])
        salt = _b64url_decode(parts[4])
        expected = _b64url_decode(parts[5])
    except (ValueError, TypeError):
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n_val,
        r=r_val,
        p=p_val,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


@dataclass(frozen=True, slots=True)
class JwtConfig:
    """Configuration for HS256 JWT signing and verification."""

    secret: str
    issuer: str | None = None
    audience: str | None = None
    default_ttl_seconds: int = 3600
    leeway_seconds: int = 0

    def __post_init__(self) -> None:
        """Validate non-empty signing secret and positive TTL."""
        if not self.secret:
            raise ValueError("JwtConfig.secret must not be empty")
        if self.default_ttl_seconds <= 0:
            raise ValueError("JwtConfig.default_ttl_seconds must be positive")
        if self.leeway_seconds < 0:
            raise ValueError("JwtConfig.leeway_seconds must not be negative")


class JwtError(UnauthorizedException):
    """Raised when a JWT is missing, malformed, expired, or fails verification."""


class JwtService:
    """Sign and verify HS256 JSON Web Tokens using Python stdlib only."""

    def __init__(self, config: JwtConfig) -> None:
        """Create a JWT service bound to ``config``."""
        self._config = config
        self._secret_bytes = config.secret.encode("utf-8")

    @property
    def config(self) -> JwtConfig:
        """Return the immutable JWT configuration."""
        return self._config

    def encode(
        self,
        claims: Mapping[str, object],
        *,
        ttl_seconds: int | None = None,
        now: float | None = None,
    ) -> str:
        """Create a signed HS256 JWT containing ``claims`` and standard timestamps."""
        issued_at = int(time.time() if now is None else now)
        ttl = self._config.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0:
            raise ValueError("ttl_seconds must be positive")

        payload: dict[str, object] = dict(claims)
        payload.setdefault("iat", issued_at)
        payload.setdefault("exp", issued_at + ttl)
        if self._config.issuer is not None:
            payload.setdefault("iss", self._config.issuer)
        if self._config.audience is not None:
            payload.setdefault("aud", self._config.audience)

        header = {"alg": "HS256", "typ": "JWT"}
        header_b64 = _b64url_encode(
            json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        payload_b64 = _b64url_encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        signature = hmac.new(self._secret_bytes, signing_input, hashlib.sha256).digest()
        return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"

    def decode(self, token: str, *, now: float | None = None) -> dict[str, object]:
        """Verify signature and standard claims, returning the decoded payload dict."""
        parts = token.split(".")
        if len(parts) != 3:
            raise JwtError("Malformed JWT token")
        header_b64, payload_b64, signature_b64 = parts

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(
            self._secret_bytes, signing_input, hashlib.sha256
        ).digest()
        try:
            provided_sig = _b64url_decode(signature_b64)
            raw_header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
            raw_payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise JwtError("Malformed JWT token") from error

        if not hmac.compare_digest(expected_sig, provided_sig):
            raise JwtError("Invalid JWT signature")
        if not isinstance(raw_header, dict) or raw_header.get("alg") != "HS256":
            raise JwtError("Unsupported JWT algorithm")
        if not isinstance(raw_payload, dict):
            raise JwtError("JWT payload must be a JSON object")

        current_time = time.time() if now is None else now
        leeway = self._config.leeway_seconds

        exp = raw_payload.get("exp")
        if isinstance(exp, (int, float)) and not isinstance(exp, bool):
            if current_time > float(exp) + leeway:
                raise JwtError("JWT token has expired")
        elif exp is not None:
            raise JwtError("Invalid JWT exp claim")

        nbf = raw_payload.get("nbf")
        if isinstance(nbf, (int, float)) and not isinstance(nbf, bool):
            if current_time + leeway < float(nbf):
                raise JwtError("JWT token is not yet valid")
        elif nbf is not None:
            raise JwtError("Invalid JWT nbf claim")

        if self._config.issuer is not None and (
            raw_payload.get("iss") != self._config.issuer
        ):
            raise JwtError("Invalid JWT issuer")
        if self._config.audience is not None and (
            raw_payload.get("aud") != self._config.audience
        ):
            raise JwtError("Invalid JWT audience")

        return {str(key): value for key, value in raw_payload.items()}


class JwtAuthGuard:
    """Guard verifying ``Authorization: Bearer <jwt>`` and populating ``request.state``.

    Routes or controllers decorated with ``@Public()`` bypass verification.
    Verified claims are stored at ``request.state['user']``, and any
    ``permissions`` claim is mirrored to ``request.state['permissions']`` so
    ``PermissionsGuard`` composes seamlessly.
    """

    def __init__(self, jwt_service: JwtService) -> None:
        """Bind the guard to a ``JwtService`` instance."""
        self._jwt = jwt_service

    def can_activate(self, context: ExecutionContext) -> bool:
        """Authenticate the incoming HTTP request via bearer JWT."""
        if is_public(context.get_handler()) or is_public(context.get_class()):
            return True

        request = context.switch_to_http().get_request()
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            raise JwtError("Missing Bearer token")
        token = auth_header[7:].strip()
        if not token:
            raise JwtError("Missing Bearer token")

        claims = self._jwt.decode(token)
        request.state["user"] = claims
        if "permissions" in claims:
            request.state["permissions"] = claims["permissions"]
        return True


class _BaseOAuth2Bearer:
    """Shared Bearer-token extractor for OpenAPI OAuth2 schemes."""

    def __init__(
        self,
        *,
        scheme_name: str,
        flows: dict[str, object],
        auto_error: bool = True,
    ) -> None:
        self.scheme_name = scheme_name
        self.flows = flows
        self.auto_error = auto_error

    def openapi_scheme(self) -> dict[str, object]:
        """Return the OpenAPI 3.1 OAuth2 securityScheme definition."""
        return {"type": "oauth2", "flows": self.flows}

    def __call__(self, request: Request) -> str | None:
        """Extract the Bearer token from ``request.headers``."""
        headers = getattr(request, "headers", None)
        auth_header = (
            headers.get("authorization", "") if isinstance(headers, Mapping) else ""
        )
        if isinstance(auth_header, str) and auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            if token:
                return token
        if self.auto_error:
            raise UnauthorizedException("Missing or invalid Bearer token")
        return None


class OAuth2PasswordBearer(_BaseOAuth2Bearer):
    """OAuth2 Password flow token extractor usable with ``Depends()`` and OpenAPI."""

    def __init__(
        self,
        token_url: str,
        *,
        scopes: Mapping[str, str] | None = None,
        scheme_name: str = "OAuth2PasswordBearer",
        auto_error: bool = True,
    ) -> None:
        """Configure an OAuth2 Password flow scheme."""
        super().__init__(
            scheme_name=scheme_name,
            flows={
                "password": {
                    "tokenUrl": token_url,
                    "scopes": dict(scopes or {}),
                }
            },
            auto_error=auto_error,
        )


class OAuth2AuthorizationCodeBearer(_BaseOAuth2Bearer):
    """OAuth2 Authorization Code flow token extractor for ``Depends()`` and OpenAPI."""

    def __init__(
        self,
        authorization_url: str,
        token_url: str,
        *,
        scopes: Mapping[str, str] | None = None,
        scheme_name: str = "OAuth2AuthorizationCodeBearer",
        auto_error: bool = True,
    ) -> None:
        """Configure an OAuth2 Authorization Code flow scheme."""
        super().__init__(
            scheme_name=scheme_name,
            flows={
                "authorizationCode": {
                    "authorizationUrl": authorization_url,
                    "tokenUrl": token_url,
                    "scopes": dict(scopes or {}),
                }
            },
            auto_error=auto_error,
        )


__all__ = [
    "JwtAuthGuard",
    "JwtConfig",
    "JwtError",
    "JwtService",
    "OAuth2AuthorizationCodeBearer",
    "OAuth2PasswordBearer",
    "Public",
    "hash_password",
    "is_public",
    "verify_password",
]
