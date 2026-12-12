<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Editor setup for the Aether workspace

The packages use independent `src` layouts, so an editor must include each package source directory in its analysis path. Without this, Pylance can report `Import "aether_core" could not be resolved` even though the workspace source is present.

The root [`pyproject.toml`](../../pyproject.toml), [`pyrightconfig.json`](../../pyrightconfig.json), and workspace `.vscode/settings.json` all point analysis tools at every package's `src` directory. Open the repository root as the editor workspace and select Python 3.12 or newer. This lets Pylance resolve public decorator signatures such as `Controller(..., tags: Sequence[str] | None)` instead of displaying `Unknown` for keyword parameters.

For an installed workspace environment, run:

```bash
uv sync --all-packages --group dev
```

Then select the `.venv` interpreter in the editor. If diagnostics remain after the paths are configured, reload the Python language server so it rereads the root project configuration.
