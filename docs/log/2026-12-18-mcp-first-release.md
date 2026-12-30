# Prepare Coscribe MCP 0.2.0 for its first public release (partly shipped)

The maintainer [chose one initial release](https://github.com/OICWS/Coscribe/issues/1275#issuecomment-7845628702).
The work planned for 0.1.0 goes into 0.2.0.

## Shipped
- The adapter pins all five engines to 0.2.0. The standalone install check
  verifies each installed version and dependency pin against the manifest.
- The Windows and Linux jobs build six source archives and six wheels, check
  the Registry manifest and install the adapter by version. The README and
  changelog describe all nine tools.

## Not verified
- A live client checking its own edit, PyPI installation and Registry discovery.

## Follow-ups
- The overseer checks `check_edit` with a live client under #1275 before
  the maintainer publishes. No package or manifest was published here.
