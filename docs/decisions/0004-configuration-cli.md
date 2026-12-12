<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# ADR 0004: Configuration and command-line boundaries

- Status: accepted
- Date: 2026-12-13

## Decisions

- Typed settings and project configuration live in the optional `aether-config` distribution. Core remains independent of configuration files and environment variables.
- Python dataclass annotations define settings shape. The first loader accepts standard JSON and prefixed environment overrides; validation occurs when settings are loaded. JSONC parsing and external secret providers require separate optional adapters.
- The repository `aether.config.json` is the CLI project manifest. It points to an importable ASGI object and declares environment/server defaults; it contains no secrets.
- `aether-cli` is a separate distribution with a standard-library argument parser. It does not import optional HTTP or server packages until a command needs them.
- `uv.lock` is the dependency resolver's source of truth. `aether.lock` is a versioned JSON install manifest containing every exact resolved package version, registry artifact hashes, the app config digest, Python requirement, and the digest of `uv.lock`.
- `aether install` verifies both lock digests and exact package records before running `uv sync --locked`; it never resolves newer versions during installation.

## Consequences

- Applications can load typed settings without installing HTTP, CLI, or validation dependencies.
- Environment overrides use predictable `PREFIX__NESTED_FIELD` names and take precedence over JSON and dataclass defaults.
- The lock contract is described by [`aether-lock.schema.json`](../schemas/aether-lock.schema.json). Aether generates it from a resolved `uv.lock`; it does not duplicate dependency solving.
- CLI commands report actionable errors when the project manifest, target module, optional HTTP package, or ASGI server is missing.
