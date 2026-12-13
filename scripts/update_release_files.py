# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Update CONTRIBUTORS.md and CHANGELOG.md after commits land on main."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRIBUTORS_PATH = ROOT / "CONTRIBUTORS.md"
CHANGELOG_PATH = ROOT / "CHANGELOG.md"

_HEADER = (
    "<!-- Copyright (c) 2026 Aether contributors. -->\n<!-- Version: 0.1.0 -->\n\n"
)


def _git_output(args: list[str]) -> str:
    return subprocess.check_output(
        ["git", *args],
        cwd=ROOT,
        text=True,
    ).strip()


def update_contributors() -> bool:
    """Regenerate ``CONTRIBUTORS.md`` from git commit authors."""
    raw = _git_output(["log", "--reverse", "--format=%aN"])
    seen: list[str] = []
    for line in raw.splitlines():
        name = line.strip()
        if not name or name.endswith("[bot]") or name in seen:
            continue
        seen.append(name)

    lines = [
        _HEADER + "# Contributors\n",
        "Thank you to everyone who has contributed to Aether:\n",
        *[f"- {name}" for name in seen],
        "",
    ]
    content = "\n".join(lines)
    if CONTRIBUTORS_PATH.is_file() and CONTRIBUTORS_PATH.read_text("utf-8") == content:
        return False
    CONTRIBUTORS_PATH.write_text(content, encoding="utf-8")
    return True


def update_changelog() -> bool:
    """Record the latest commit subject in ``CHANGELOG.md`` if not present."""
    if not CHANGELOG_PATH.is_file():
        return False
    subject = _git_output(["log", "-1", "--pretty=%s"])
    short_sha = _git_output(["log", "-1", "--pretty=%h"])
    if not subject or "[skip ci]" in subject:
        return False

    text = CHANGELOG_PATH.read_text(encoding="utf-8")
    if short_sha in text or subject in text:
        return False

    entry = f"- {subject} (`{short_sha}`)\n"
    marker = "### Changed\n\n"
    if marker in text:
        updated = text.replace(marker, f"{marker}{entry}", 1)
    else:
        updated = text.rstrip() + f"\n\n{entry}"
    CHANGELOG_PATH.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    """Update CONTRIBUTORS.md and CHANGELOG.md and report changes."""
    changed_contributors = update_contributors()
    changed_changelog = update_changelog()
    print(
        f"Updated CONTRIBUTORS.md={changed_contributors}, "
        f"CHANGELOG.md={changed_changelog}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
