# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Update CONTRIBUTORS.md and CHANGELOG.md after commits land on main."""

from __future__ import annotations

import subprocess
from collections import Counter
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


def _contributor_stats() -> tuple[dict[str, int], dict[str, str], dict[str, int]]:
    raw_log = _git_output(["log", "--reverse", "--format=%aN|%ad", "--date=short"])
    counts: Counter[str] = Counter()
    last_active: dict[str, str] = {}
    for line in raw_log.splitlines():
        if "|" not in line:
            continue
        name, date_str = (part.strip() for part in line.split("|", 1))
        if not name or name.endswith("[bot]"):
            continue
        counts[name] += 1
        last_active[name] = date_str

    files_raw = _git_output(["log", "--name-only", "--pretty=format:"])
    area_counts: Counter[str] = Counter()
    for path in files_raw.splitlines():
        cleaned = path.strip()
        if not cleaned:
            continue
        if cleaned.startswith("packages/"):
            area_counts["Packages"] += 1
        elif cleaned.startswith("tests/"):
            area_counts["Tests"] += 1
        elif cleaned.startswith("docs/") or cleaned.endswith(".md"):
            area_counts["Docs"] += 1
        elif cleaned.startswith("examples/"):
            area_counts["Examples"] += 1
        else:
            area_counts["Tooling & CI"] += 1

    return dict(counts), last_active, dict(area_counts)


def update_contributors() -> bool:
    """Regenerate ``CONTRIBUTORS.md`` with badges, tables, and Mermaid charts."""
    counts, last_active, area_counts = _contributor_stats()
    total_commits = sum(counts.values())
    contributor_total = len(counts)

    badges = "\n".join(
        [
            f"![Contributors](https://img.shields.io/badge/Contributors-"
            f"{contributor_total}-blue?style=flat-square&logo=github)",
            f"![Commits](https://img.shields.io/badge/Commits-"
            f"{total_commits}-brightgreen?style=flat-square&logo=git)",
            "![Python](https://img.shields.io/badge/Python-"
            "3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)",
            "![License](https://img.shields.io/badge/License-"
            "MIT-yellow?style=flat-square)",
            "",
        ]
    )

    table_rows = [
        "| Avatar | Contributor | Commits | Share | Last Active |",
        "| :---: | :--- | :---: | :---: | :---: |",
    ]
    for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        share = (count / total_commits * 100.0) if total_commits else 0.0
        date_str = last_active.get(name, "-")
        table_rows.append(
            f"| 🧑‍💻 | **{name}** | `{count}` | `{share:.1f}%` | `{date_str}` |"
        )

    pie_lines = [
        "```mermaid",
        "pie showData",
        '    title "Commits by Contributor"',
        *[f'    "{name}" : {count}' for name, count in counts.items()],
        "```",
    ]

    areas = ["Packages", "Tests", "Docs", "Examples", "Tooling & CI"]
    area_values = [str(area_counts.get(area, 0)) for area in areas]
    area_labels = ", ".join(f'"{area}"' for area in areas)
    bar_lines = [
        "```mermaid",
        "xychart-beta",
        '    title "File Changes by Repository Area"',
        f"    x-axis [{area_labels}]",
        '    y-axis "File Touches" 0 --> '
        + str(max([int(v) for v in area_values] + [10]) + 10),
        f"    bar [{', '.join(area_values)}]",
        "```",
    ]

    sections = [
        _HEADER + "# 🌟 Aether Contributors\n",
        badges,
        "Thank you to everyone building **Aether** — the modular, "
        "async-first, Nest-inspired Python framework.\n",
        "## 👥 Contributor Roster\n",
        "\n".join(table_rows) + "\n",
        "## 📊 Contribution Breakdown\n",
        "\n".join(pie_lines) + "\n",
        "## 📈 Activity by Repository Area\n",
        "\n".join(bar_lines) + "\n",
        "---\n",
        "> 🤖 *This file is automatically updated on every merge to `main` "
        "via [post-merge.yml](.github/workflows/post-merge.yml).*\n",
    ]
    content = "\n".join(sections)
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
