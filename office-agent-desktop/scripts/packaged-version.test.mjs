import assert from "node:assert/strict";
import { test } from "node:test";
import { assertPackagedVersion } from "./packaged-version.mjs";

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
