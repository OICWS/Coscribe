import assert from "node:assert/strict";

/** A packaged desktop shell and its bundled server must agree with the build. */
export function assertPackagedVersion(expected, desktop, server) {
  assert.equal(desktop.version, expected.version, "Desktop app version differs from the build");
  assert.equal(server.version, expected.version, "Bundled server version differs from the build");
  assert.equal(desktop.update_channel, expected.update_channel, "Desktop update channel differs from the build");
  assert.equal(server.update_channel, expected.update_channel, "Bundled server update channel differs from the build");
}
