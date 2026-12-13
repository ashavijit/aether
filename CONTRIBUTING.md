<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Contributing to Aether

Thank you for contributing to Aether. Please review [`AGENTS.md`](AGENTS.md), [`BUILD_PLAN.md`](BUILD_PLAN.md), and [`STRUCTURE_AND_FEATURES.md`](STRUCTURE_AND_FEATURES.md) before opening a pull request.

## Local setup

```bash
uv sync --all-packages --all-extras --group dev
python3 scripts/check.py
```

## Pull request checklist

- Zero `typing.Any` in `packages/`, `examples/`, and `tests/`.
- All public classes and callables include JSDoc-style docstrings.
- `ruff format --check`, `ruff check`, `mypy`, and `unittest` pass.
- `CHANGELOG.md` and relevant documentation under `docs/` are updated.
