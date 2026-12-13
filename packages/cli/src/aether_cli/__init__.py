# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Command-line entry point for Aether applications."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from aether_cli.parser import dispatch, make_parser

__version__ = "0.1.1"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Aether command-line interface and return its process status."""
    parser = make_parser()
    arguments = parser.parse_args(argv)
    try:
        return dispatch(arguments)
    except (ImportError, AttributeError, OSError, ValueError, RuntimeError) as error:
        print(f"aether: {error}", file=sys.stderr)
        return 1


__all__ = ["__version__", "main"]
