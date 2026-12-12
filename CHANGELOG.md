<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Changelog

Package versions are managed independently. Entries name the distributions they apply to.

## 0.1.0 — unreleased

### Added

- `aether-di`: module-scoped providers, dependency validation, async scopes, and cleanup.
- `aether-core`: module composition and application lifecycle.
- `aether`: public facade.
- `aether-testing`: async test application and provider overrides.
- `aether-http`: ASGI controllers, request binding, middleware, guards, interceptors,
  exception filters, and OpenAPI/Swagger/ReDoc support.
- `aether-config`: typed JSON settings and prefixed environment overrides.
- `aether-cli`: project config checking, app inspection, generators, server commands,
  and versioned dependency-lock handling.
- Modular hello-world and feature-oriented CRUD API examples.

### Changed

- Added the modular in-memory CRUD HTTP example and its ASGI behavior coverage.
- Clarified `HEAD` and no-content response behavior in the HTTP guide.
- Added package source paths for Pyright/Pylance and mypy across all distributions.
