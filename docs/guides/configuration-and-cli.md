<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Configuration and CLI

`aether-config` and `aether-cli` are optional distributions. Core applications do not read files or process environment variables unless the application opts in.

## Project configuration

The repository's [`aether.config.json`](../../aether.config.json) selects the ASGI import target and server defaults. Keep secrets out of this file; use environment variables for values that vary between environments.

```json
{
  "_copyright": "Copyright (c) 2026 Aether contributors.",
  "_version": "0.1.0",
  "application": "examples.modular_api.main:app",
  "environment": "production",
  "server": {
    "host": "0.0.0.0",
    "port": 8000,
    "workers": 2
  }
}
```

Settings use dataclass annotations as their schema and reject unknown fields or invalid types. Environment variables override JSON values using `AETHER__SERVER__PORT=9000` style names. `ProjectConfig.load(file="aether.config.json", env_prefix="AETHER")` loads the CLI project settings. The generic `Settings.load` API supports application-owned dataclass settings with the same JSON and environment precedence.

The initial loader accepts standard JSON. JSONC parsing and external secret providers are intentionally separate future adapters. Environment values should carry secrets; avoid logging loaded settings.

## Commands

Install `aether[cli,http,server]` in a project to use the CLI and run ASGI services. From this workspace, run `uv sync --all-packages --all-extras --group dev`, then use:

```bash
uv run aether config-check
uv run aether inspect modules
uv run aether inspect providers
uv run aether inspect routes
uv run aether dev
```

`aether dev` enables Uvicorn reload. For production, run `aether prod` to generate/update `aether.config.json` with `environment: "production"` and write `aether.lock`, then install and start:

```bash
uv run aether prod --app examples.modular_api.main:app --host 0.0.0.0 --port 8000 --workers 2
uv run aether install          # or: aether install --from-lock
uv run aether start
```

`uv.lock` resolves exact versions and registry artifact hashes. `aether lock` copies those resolved package records into the versioned `aether.lock` schema and records digests for both the project configuration and resolver lock. `aether start` rejects changed lock inputs; `aether install` verifies them and runs a locked sync without updating versions. The schema is available at [`docs/schemas/aether-lock.schema.json`](../schemas/aether-lock.schema.json).

This workspace does not yet contain generated `uv.lock` or `aether.lock` files: the implementation environment has no `uv` executable, so exact third-party versions and artifact hashes cannot be resolved here. Install `uv`, generate both locks with the commands above, and commit them before production deployment. `aether start` requires the manifest to declare `environment: "production"` and always verifies the lock.

`aether new NAME` creates a modular Nest-like project skeleton (`app_module.py`, `app_controller.py`, `app_service.py`, `main.py`, `tests/test_app_e2e.py`, `aether.config.json`, `pyproject.toml`). `aether generate` (alias `g`) supports `module`, `controller`, `service`, `middleware`, `guard`, `interceptor`, `filter`, `pipe`, `gateway`, and `resource` (scaffolding a full feature folder with DTOs and entities). `aether inspect` reads module declarations without starting providers; route inspection requires `aether-http`. Additional CLI commands include `aether info`, `aether doctor`, `aether test [--coverage]`, and `aether build`. You can also invoke the CLI via `python -m aether_cli`.

See the [HTTP guide](http.md) for the runnable modular CRUD application and its API documentation.
