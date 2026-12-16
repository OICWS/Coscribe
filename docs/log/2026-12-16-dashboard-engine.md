# Dashboard rendering as a standalone engine (shipped)

The live panel and an outside client need to read the same companion folder and show the
same figures. [Decision 0069](../decisions/0069-office-engines-are-packages-the-app-and-plugins-share.md)
puts the format in one engine.

## Shipped

- [coscribe-dashboard](../../office-agent/packages/coscribe-dashboard/README.md) owns the page
  marker, folder naming, data reader and HTML rendering. Its wheel includes the source script,
  d3 and its licence. The package has no runtime dependencies.
- The app still owns file operations, panel controls, request permissions and sandboxing.
  The Dashboard browser test checked data refresh and the source popup. A simulated data read
  failure left the input files intact and returned a page reporting the error.
- The standalone install workflow checks the wheel on Linux and Windows.

## Not verified

- A packaged Windows desktop session.

## Follow-ups

- The command line and MCP plugin are D2 and D3 in #1261.
