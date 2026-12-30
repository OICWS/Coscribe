import assert from "node:assert/strict";
import { test } from "node:test";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runInNewContext } from "node:vm";
import { assertPackagedVersion, readDesktopIdentity } from "./packaged-version.mjs";

const stable = { version: "1.2.3", update_channel: "stable" };
const preview = { version: "1.2.4-beta.1", update_channel: "unknown" };

test("desktop and server version and channel must match the requested build", () => {
  assert.doesNotThrow(() => assertPackagedVersion(stable, stable, stable));
  assert.doesNotThrow(() => assertPackagedVersion(preview, preview, preview));
  assert.throws(() => assertPackagedVersion(stable, stable, { ...stable, version: "1.2.2" }), /server version/);
  assert.throws(() => assertPackagedVersion(stable, { ...stable, version: "1.2.2" }, stable), /Desktop app version/);
  assert.throws(() => assertPackagedVersion(stable, { ...stable, update_channel: "unknown" }, stable), /Desktop update channel/);
  assert.throws(() => assertPackagedVersion(stable, stable, { ...stable, update_channel: "unknown" }), /server update channel/);
});

test("the serialized Electron callback reads the running app version and its package channel", async () => {
  const dir = mkdtempSync(join(tmpdir(), "packaged-identity-"));
  try {
    // Different manifest version ensures the running app version remains authoritative.
    writeFileSync(join(dir, "package.json"), JSON.stringify({ version: "0.0.0", coscribeUpdateChannel: "stable" }));
    // No import callback, module closure, or require in this evaluation context.
    const evaluate = runInNewContext(`(${readDesktopIdentity.toString()})`, { process });
    const identity = await evaluate({ app: { getAppPath: () => dir, getVersion: () => stable.version } });
    assert.deepEqual({ ...identity }, stable);
    writeFileSync(join(dir, "package.json"), JSON.stringify({ coscribeUpdateChannel: "unknown" }));
    const wrongChannel = await evaluate({ app: { getAppPath: () => dir, getVersion: () => stable.version } });
    assert.throws(() => assertPackagedVersion(stable, wrongChannel, stable), /Desktop update channel/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
