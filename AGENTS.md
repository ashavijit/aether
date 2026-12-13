<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Agent instructions

These instructions apply to all work in this repository. Follow them before editing files, proposing implementation changes, or changing public APIs.

## Required reading

1. Read [`BUILD_PLAN.md`](BUILD_PLAN.md) for the implementation phases, architecture constraints, Python style, and review checklist.
2. Read [`STRUCTURE_AND_FEATURES.md`](STRUCTURE_AND_FEATURES.md) for the current repository layout, package boundaries, and feature sequencing.
3. Read the relevant sections of [`idea.raw.md`](idea.raw.md) for intended product behavior. Treat it as source material, not permission to implement every listed feature immediately.
4. Inspect the existing code and project configuration before deciding where or how to make a change.

If these documents conflict, preserve the narrower initial scope and dependency boundaries in `STRUCTURE_AND_FEATURES.md` and `BUILD_PLAN.md`. Record meaningful unresolved design conflicts; do not silently invent public behavior.

## Mandatory implementation rules

- Work only on the requested task and the active build-plan phase. Do not implement later-phase features as a side effect.
- Keep changes focused, reviewable, and consistent with existing conventions. Do not reformat or reorganize unrelated files.
- Use modern, readable Python: Python 3.12+, four-space indentation, type public APIs, descriptive names, small cohesive functions, and normal underscore filenames. Follow the style rules in `BUILD_PLAN.md`.
- Add a concise docstring to every public class and callable so IDE hover help describes purpose, arguments/behavior, and lifecycle where relevant.
- Add copyright and `Version: 0.1.0` headers to repository files, including `py.typed`. Define each distribution's installable version in its `__version__` and read it dynamically in `pyproject.toml`; update file headers and changelog entries during releases.
- Keep decorators declarative. They may attach metadata; they must not instantiate services, perform I/O, or start runtimes.
- Keep decorators and resolvers IDE/Pylance-friendly: bind `TypeVar`s (`Decorated`, `HandlerT`) rather than returning union types (`T | Handler`), provide `@overload`s on polymorphic resolvers (`resolve`), put `...` bodies on `Protocol` methods, and ship `.pyi` stubs for native extensions.
- Ensure every Aether backend app/example includes validated `aether.config.json` and `aether.lock` manifests and loads/verifies them at runtime.
- Keep Rust native modules small, focused, and split by responsibility (`router`, `response`, `worker`, `server`, `lib`).
- Enforce module imports and exports. Never make private providers visible through an implicit global container.
- Preserve dependency direction: core and DI must not depend on HTTP; integrations must use public extension interfaces; optional features must remain optional.
- Keep reflection and annotation compilation at metadata/bootstrap time, not in the per-request hot path. Never use `eval` to resolve annotations.
- Make async and resource ownership explicit. Close resources deterministically, including after partial startup failure, and shut down in reverse dependency order.
- Do not add a dependency, public API, compatibility shim, global registry, or abstraction without a concrete need and documentation.
- Keep examples idiomatic and executable in shape. Never compress Python snippets into run-together lines.

## Required workflow

1. Identify the active phase and the user-requested outcome.
2. Inspect relevant files and existing behavior before editing.
3. If the task requires a public API or architecture decision not settled by the docs, document the decision and its rationale before relying on it. Choose the smallest consistent behavior when the choice is routine and reversible.
4. Implement the smallest complete change. Update focused tests and documentation for behavior changes.
5. Run relevant checks (`ruff`, `mypy --strict`, `pyright` / Pylance parity, `scripts/check.py`, `unittest` with branch coverage >= 90%, and `cargo fmt`/`cargo clippy` when Rust changes) when the user asks for verification or the task requires it. Do not claim checks were run if they were not.
6. Review the diff for unrelated edits, dependency-boundary violations, unclear naming, and stale examples before reporting completion.

## Scope and safety

- Do not start a later phase until the current phase's exit conditions in `BUILD_PLAN.md` are met.
- Do not add databases, network services, distributed messaging, job scheduling, microservices, native extensions, or production integrations unless explicitly requested for the current task.
- Do not change package layout or split distributions without a concrete requirement and an architecture note.
- Do not remove user-authored content or overwrite existing work unrelated to the request.
- When requirements are ambiguous, continue independent work and ask only about decisions that materially affect behavior or compatibility.

## Completion report

Report the files changed, the behavior or guidance added, and the checks actually performed. Call out unresolved design decisions that block the next phase. Keep the report concise and do not describe planned checks as completed checks.
