# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Tests for stdlib HS256 JWT auth, scrypt hashing, and ``JwtAuthGuard``."""

from __future__ import annotations

import secrets
import unittest

from aether import Module
from aether_http import (
    Controller,
    Get,
    JwtAuthGuard,
    JwtConfig,
    JwtError,
    JwtService,
    PermissionsGuard,
    Public,
    Request,
    RequirePermissions,
    UseGuards,
    hash_password,
    verify_password,
)
from aether_testing import TestApplication


class JwtAuthTests(unittest.IsolatedAsyncioTestCase):
    """Cover JWT signing/verification, scrypt hashing, and guard integration."""

    def test_encode_and_decode_roundtrip(self) -> None:
        key = secrets.token_urlsafe(24)
        service = JwtService(JwtConfig(secret=key, issuer="aether", audience="api"))
        token = service.encode({"sub": "user_1", "role": "admin"}, now=1000.0)
        claims = service.decode(token, now=1050.0)
        self.assertEqual(claims["sub"], "user_1")
        self.assertEqual(claims["role"], "admin")
        self.assertEqual(claims["iss"], "aether")
        self.assertEqual(claims["aud"], "api")

    def test_rejects_expired_bad_sig_issuer_and_audience(self) -> None:
        key_a = secrets.token_urlsafe(24)
        key_b = secrets.token_urlsafe(24)
        service = JwtService(
            JwtConfig(
                secret=key_a,
                issuer="aether",
                audience="api",
                default_ttl_seconds=60,
            )
        )
        token = service.encode({"sub": "u1"}, now=1000.0)

        with self.assertRaisesRegex(JwtError, "expired"):
            service.decode(token, now=1061.0)

        other_secret = JwtService(
            JwtConfig(secret=key_b, issuer="aether", audience="api")
        )
        with self.assertRaisesRegex(JwtError, "signature"):
            other_secret.decode(token, now=1010.0)

        wrong_iss = JwtService(JwtConfig(secret=key_a, issuer="other", audience="api"))
        with self.assertRaisesRegex(JwtError, "issuer"):
            wrong_iss.decode(token, now=1010.0)

        wrong_aud = JwtService(
            JwtConfig(secret=key_a, issuer="aether", audience="mobile")
        )
        with self.assertRaisesRegex(JwtError, "audience"):
            wrong_aud.decode(token, now=1010.0)

    def test_scrypt_password_hashing(self) -> None:
        sample_pw = f"pw-{secrets.token_hex(8)}"
        encoded = hash_password(sample_pw)
        self.assertTrue(encoded.startswith("scrypt$"))
        self.assertTrue(verify_password(sample_pw, encoded))
        self.assertFalse(verify_password("wrong-value", encoded))
        self.assertFalse(verify_password(sample_pw, "not-a-hash"))

    async def test_jwt_guard_with_public_and_permissions(self) -> None:
        jwt_service = JwtService(JwtConfig(secret=secrets.token_urlsafe(24)))

        @Controller("/secure")
        @UseGuards(JwtAuthGuard(jwt_service), PermissionsGuard())
        class SecureController:
            @Public()
            @Get("/ping")
            async def ping(self) -> dict[str, bool]:
                return {"ok": True}

            @Get("/me")
            async def me(self, request: Request) -> dict[str, object]:
                return {"user": request.state["user"]}

            @RequirePermissions("payments:write")
            @Get("/pay")
            async def pay(self) -> dict[str, bool]:
                return {"paid": True}

        @Module(controllers=[SecureController])
        class AppModule:
            pass

        async with TestApplication(AppModule) as app:
            async with app.create_http_client() as client:
                # @Public route bypasses JWT
                self.assertEqual((await client.get("/secure/ping")).status_code, 200)

                # Missing token -> 401
                self.assertEqual((await client.get("/secure/me")).status_code, 401)

                # Valid token without permission
                user_token = jwt_service.encode(
                    {"sub": "alice", "permissions": ["payments:read"]}
                )
                me_resp = await client.get(
                    "/secure/me",
                    headers={"Authorization": f"Bearer {user_token}"},
                )
                self.assertEqual(me_resp.status_code, 200)
                me_payload = me_resp.json()
                assert isinstance(me_payload, dict)
                user_obj = me_payload["user"]
                assert isinstance(user_obj, dict)
                self.assertEqual(user_obj["sub"], "alice")

                # Missing required permission -> 403
                denied = await client.get(
                    "/secure/pay",
                    headers={"Authorization": f"Bearer {user_token}"},
                )
                self.assertEqual(denied.status_code, 403)

                # With required permission -> 200
                admin_token = jwt_service.encode(
                    {"sub": "admin", "permissions": ["payments:write"]}
                )
                allowed = await client.get(
                    "/secure/pay",
                    headers={"Authorization": f"Bearer {admin_token}"},
                )
                self.assertEqual(allowed.status_code, 200)
                self.assertEqual(allowed.json(), {"paid": True})


if __name__ == "__main__":
    unittest.main()
