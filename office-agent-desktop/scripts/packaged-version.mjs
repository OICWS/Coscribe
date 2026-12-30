import assert from "node:assert/strict";

/** A packaged desktop shell and its bundled server must agree with the build. */
export function assertPackagedVersion(expected, desktop, server) {
  assert.equal(desktop.version, expected.version, "Desktop app version differs from the build");
  assert.equal(server.version, expected.version, "Bundled server version differs from the build");
  assert.equal(desktop.update_channel, expected.update_channel, "Desktop update channel differs from the build");
  assert.equal(server.update_channel, expected.update_channel, "Bundled server update channel differs from the build");
}

// Playwright serializes this callback into Electron's main process, without a dynamic import
// callback. Resolve built-ins there so fs retains Electron's ASAR support.
export function readDesktopIdentity({ app }) {
  const { readFileSync } = process.getBuiltinModule("fs");
  const { join } = process.getBuiltinModule("path");
  const packageJson = JSON.parse(readFileSync(join(app.getAppPath(), "package.json"), "utf8"));
  return { version: app.getVersion(), update_channel: packageJson.coscribeUpdateChannel };
}
