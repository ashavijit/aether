# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Lifecycle-managed async scheduling for Aether."""

from __future__ import annotations

__version__ = "0.1.0"

from aether_jobs.scheduler import (
    Interval,
    ScheduledJob,
    ScheduleModule,
    SchedulerService,
)

__all__ = [
    "__version__",
    "Interval",
    "ScheduleModule",
    "ScheduledJob",
    "SchedulerService",
]
