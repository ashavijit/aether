# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Standardized typed pagination models and helper."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PageRequest:
    """1-based page number and page size parameters."""

    page: int = 1
    page_size: int = 20

    def __post_init__(self) -> None:
        """Validate positive page and page_size bounds."""
        if self.page < 1:
            raise ValueError("page must be at least 1")
        if self.page_size < 1:
            raise ValueError("page_size must be at least 1")

    @property
    def offset(self) -> int:
        """Return the 0-based slice offset."""
        return (self.page - 1) * self.page_size


@dataclass(frozen=True, slots=True)
class Page[T]:
    """Paginated slice of items with total count metadata."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


def paginate[T](items: Sequence[T], request: PageRequest) -> Page[T]:
    """Slice ``items`` according to ``request`` and return a ``Page[T]``."""
    total = len(items)
    total_pages = max(1, math.ceil(total / request.page_size))
    start = request.offset
    end = start + request.page_size
    return Page(
        items=list(items[start:end]),
        total=total,
        page=request.page,
        page_size=request.page_size,
        total_pages=total_pages,
    )


__all__ = ["Page", "PageRequest", "paginate"]
