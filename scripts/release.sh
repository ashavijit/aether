#!/usr/bin/env bash
# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
# Auto-release script for Aether:
#   - Local usage: ./scripts/release.sh v0.2.0   (validates, tags, and pushes tag)
#   - CI usage:    ./scripts/release.sh --ci     (builds wheels/sdists and publishes GitHub Release)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ "${1:-}" == "--ci" ]]; then
  TAG="${GITHUB_REF_NAME:-$(git describe --tags --exact-match)}"
  if [[ ! "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
    echo "Invalid release tag: $TAG" >&2
    exit 1
  fi

  rm -rf dist
  uv run ruff format --check packages tests examples scripts benchmarks
  uv run ruff check packages tests examples scripts benchmarks
  uv run mypy
  uv run python -m unittest discover -s tests -t .
  uv build --all-packages

  (
    cd dist
    if command -v sha256sum >/dev/null 2>&1; then
      sha256sum *.whl *.tar.gz > SHA256SUMS.txt
    else
      shasum -a 256 *.whl *.tar.gz > SHA256SUMS.txt
    fi
  )

  if gh release view "$TAG" >/dev/null 2>&1; then
    gh release upload "$TAG" dist/* --clobber
  else
    gh release create "$TAG" dist/* \
      --title "Aether $TAG" \
      --generate-notes
  fi
  echo "Published GitHub release $TAG with $(ls -1 dist | wc -l | tr -d ' ') artifacts."
  exit 0
fi

TAG="${1:-}"
if [[ -z "$TAG" || ! "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
  echo "Usage: $0 <vX.Y.Z | --ci>" >&2
  exit 1
fi

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Working tree is not clean. Commit or stash changes before tagging." >&2
  exit 1
fi

git tag -a "$TAG" -m "Release Aether $TAG"
git push origin "$TAG"
echo "Pushed tag $TAG. GitHub Actions will build and publish the release."
