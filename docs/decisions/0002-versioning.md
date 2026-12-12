<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# ADR 0002: Copyright headers and package versioning

- Status: accepted
- Date: 2026-12-13

## Decisions

- Every repository source, configuration, and documentation file carries a copyright notice and file version header. The `py.typed` marker keeps that metadata as comments; the header does not change the marker's typed/partial status.
- Each independently published distribution follows semantic versioning and owns one version in its package root `__version__` constant. Its `pyproject.toml` reads that value dynamically, avoiding two version values that can drift.
- The header version identifies the release line of the file. Release tooling updates it together with the owning distribution's `__version__`; package metadata remains the installable version source.
- The public `aether` facade has its own version, independent from implementation packages. Compatible implementation packages may release on different schedules; their dependency constraints define supported combinations.
- While a distribution is `0.x`, public API changes may be breaking between minor releases and must be documented in its changelog.
- Public callable APIs have docstrings so IDE hovers show their purpose and lifecycle/behavior. Internal helpers may remain undocumented unless their behavior is non-obvious.

## Consequences

- Release tooling must update source headers, package root version constants, package metadata, and changelog entries for each changed distribution.
- A release must verify that facade and implementation dependency constraints describe a compatible set.
