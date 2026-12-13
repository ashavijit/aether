# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Global typed configuration and audit token module."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from aether import Global, Module, Provider, Token
from aether_config import Settings

_SETTINGS_PATH = Path(__file__).resolve().parents[1] / "settings.json"


@dataclass(frozen=True, slots=True)
class AppSettings(Settings):
    """Typed application settings loaded from ``settings.json`` and env."""

    app_name: str = "Aether Users API"
    api_version: str = "1.0.0"
    admin_token: str = "secret-admin-token"


class AuditLogger(Protocol):
    """Structural protocol for audit event recording."""

    events: list[str]

    def record(self, event: str) -> None:
        """Record an audit event string."""


AUDIT_LOGGER = Token[AuditLogger]("audit_logger")


class InMemoryAuditLogger:
    """In-memory audit logger bound to ``AUDIT_LOGGER``."""

    def __init__(self) -> None:
        """Initialize an empty audit log."""
        self.events: list[str] = []

    def record(self, event: str) -> None:
        """Append an event to the audit log."""
        self.events.append(event)


def load_app_settings() -> AppSettings:
    """Load ``AppSettings`` from ``settings.json`` with ``AETHER_APP`` overrides."""
    return AppSettings.load(file=_SETTINGS_PATH, env_prefix="AETHER_APP")


@Global()
@Module(
    providers=[
        Provider(provide=AppSettings, use_factory=load_app_settings),
        Provider(provide=AUDIT_LOGGER, use_class=InMemoryAuditLogger),
    ],
    exports=[AppSettings, AUDIT_LOGGER],
)
class SharedConfigModule:
    """Expose global settings and audit logging to all feature modules."""
