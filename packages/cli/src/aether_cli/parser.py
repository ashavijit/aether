# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Argument parser and command dispatcher for the Aether CLI."""

from __future__ import annotations

import argparse
from pathlib import Path

from aether_config import ProjectConfig

from aether_cli.commands import (
    DEFAULT_CONFIG_FILE,
    check_lock,
    generate_component,
    lock_path,
    new_project,
    run_build,
    run_config_check,
    run_doctor,
    run_info,
    run_inspect,
    run_install,
    run_prod,
    run_repl,
    run_server,
    run_test,
    validate_config,
    write_lock,
)

_GENERATE_KINDS = (
    "module",
    "controller",
    "service",
    "middleware",
    "guard",
    "interceptor",
    "filter",
    "pipe",
    "gateway",
    "resource",
)


def make_parser() -> argparse.ArgumentParser:
    """Create the top-level ``aether`` argument parser."""
    parser = argparse.ArgumentParser(prog="aether")
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG_FILE, help="project JSON file"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config-check", help="validate project configuration")
    commands.add_parser("info", help="show Aether CLI and runtime information")
    commands.add_parser("doctor", help="diagnose environment, config, lock, and graph")
    commands.add_parser("build", help="validate config and build distributions")
    test_parser = commands.add_parser("test", help="run project unit and E2E tests")
    test_parser.add_argument("-s", "--start-dir", default="tests")
    test_parser.add_argument("--coverage", action="store_true")
    test_parser.add_argument("--fail-under", type=int, default=90)
    commands.add_parser("lock", help="write aether.lock from the resolved uv.lock")
    install_parser = commands.add_parser(
        "install", help="install exact locked dependencies"
    )
    install_parser.add_argument(
        "--from-lock",
        action="store_true",
        help="install pinned registry versions directly from aether.lock",
    )
    prod = commands.add_parser(
        "prod",
        help="generate production aether.config.json and aether.lock",
    )
    prod.add_argument("--app", dest="application", default=None)
    prod.add_argument("--host", default=None)
    prod.add_argument("--port", type=int, default=None)
    prod.add_argument("--workers", type=int, default=None)
    for name in ("dev", "start"):
        srv = commands.add_parser(name, help=f"run the configured app ({name})")
        srv.add_argument(
            "--engine",
            choices=("uvicorn", "native", "rust"),
            default="uvicorn",
            help="HTTP server engine (default: uvicorn)",
        )
    inspect = commands.add_parser("inspect", help="inspect app declarations")
    inspect.add_argument("target", choices=("modules", "providers", "routes"))
    repl = commands.add_parser("repl", help="open an interactive DI container REPL")
    repl.add_argument(
        "--debug",
        action="store_true",
        help="print the booted DI graph and exit without opening an interactive prompt",
    )
    new = commands.add_parser("new", help="create a modular Aether project")
    new.add_argument("name")
    generate = commands.add_parser(
        "generate",
        aliases=["g"],
        help="generate a Python component or feature resource",
    )
    generate.add_argument("kind", choices=_GENERATE_KINDS)
    generate.add_argument("name")
    return parser


def dispatch(arguments: argparse.Namespace) -> int:
    """Execute the parsed CLI command and return its exit code."""
    if arguments.command == "new":
        return new_project(arguments.name)
    if arguments.command == "info":
        return run_info()
    config_path = Path(arguments.config)
    if arguments.command == "doctor":
        return run_doctor(config_path)
    if arguments.command == "build":
        return run_build(config_path)
    if arguments.command == "test":
        return run_test(
            test_dir=arguments.start_dir,
            with_coverage=arguments.coverage,
            fail_under=arguments.fail_under,
        )
    if arguments.command in {"generate", "g"}:
        return generate_component(
            arguments.kind, arguments.name, config_path=config_path
        )
    if arguments.command == "prod":
        return run_prod(
            config_path,
            application=arguments.application,
            host=arguments.host,
            port=arguments.port,
            workers=arguments.workers,
        )
    config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
    if not config.application and arguments.command != "config-check":
        raise ValueError("Set 'application' to an importable module:object target")
    if arguments.command == "config-check":
        return run_config_check(config_path, config)
    if arguments.command == "lock":
        write_lock(config_path)
        print(f"Wrote {lock_path(config_path)}")
        return 0
    if arguments.command == "install":
        validate_config(config)
        check_lock(config_path, config)
        return run_install(config_path, from_lock=arguments.from_lock)
    if arguments.command in {"dev", "start"}:
        if arguments.command == "start":
            if config.environment != "production":
                raise ValueError("aether start requires environment='production'")
            check_lock(config_path, config)
        return run_server(
            config,
            development=arguments.command == "dev",
            engine=getattr(arguments, "engine", "uvicorn"),
        )
    if arguments.command == "inspect":
        return run_inspect(config, arguments.target)
    if arguments.command == "repl":
        return run_repl(config, debug_only=arguments.debug)
    raise ValueError(f"Unsupported command {arguments.command!r}")


__all__ = ["dispatch", "make_parser"]
