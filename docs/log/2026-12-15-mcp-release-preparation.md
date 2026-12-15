# MCP 0.1.0 release preparation (#1275)

## Shipped

Prepared an unreleased changelog and installation guide for both engines. The adapter,
both exact engine pins, the workspace lock and Registry manifest already say 0.1.0.
The new Windows and Linux jobs use the matching CI build, collect dependencies, then
install by version in an empty environment with indexes disabled. The smoke check
compares both documents with the four tool summaries reported over stdio.

## Checked

Built three sdists and wheels locally. An isolated Linux version install read the sample
PDF and built and checked a presentation without the desktop app. The manifest validated
against the Registry schema dated 2025-12-11. The workflow parsed as YAML.

## Not verified

Live OpenCode, PyPI installation, Registry discovery and publication. CI owns the two
clean runner checks.

## Follow-ups

Collins controls release. No release, upload to a registry or tag was made.
