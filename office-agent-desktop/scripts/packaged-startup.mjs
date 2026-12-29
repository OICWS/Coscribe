import assert from "node:assert/strict";
import { assertPackagedVersion } from "./packaged-version.mjs";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
const { _electron: electron } = createRequire(resolve(here, "../../office-agent/frontend/package.json"))("@playwright/test");
const executablePath = resolve(process.argv[2]);
const launchTimeout = 180_000;
const manifest = JSON.parse(readFileSync(resolve(here, "../package.json"), "utf8"));
const expected = {
  version: process.env.COSCRIBE_BUILD_VERSION || manifest.version,
  update_channel: process.env.COSCRIBE_BUILD_UPDATE_CHANNEL || manifest.coscribeUpdateChannel,
};

for (const scenario of ["fresh", "upgrade", "damaged database"]) {
  const data = mkdtempSync(join(tmpdir(), "coscribe-packaged-"));
  const state = join(data, "state");
  const legacyTitle = join(state, "legacy.title");
  const db = join(state, "chats", "runtime_lg_checkpoints.sqlite");
  let app;
  try {
    mkdirSync(state);
    writeFileSync(join(data, ".env"), [
      "COSCRIBE_BACKGROUND_ON_CLOSE=false",
      // This synthetic startup fixture never contacts a public service.
      "COSCRIBE_UPDATE_CHECK=false",
      ...(scenario === "upgrade" ? ["COSCRIBE_DEFAULT_MODEL=openai:gpt-test", "OPENAI_API_KEY="] : []),
      "",
    ].join("\n"));
    if (scenario === "upgrade") {
      writeFileSync(join(state, "legacy.workspace"), data);
      writeFileSync(legacyTitle, Buffer.from([255]));
    } else if (scenario === "damaged database") {
      mkdirSync(join(state, "chats"));
      writeFileSync(db, "damaged database");
    }
    app = await electron.launch({
      executablePath,
      args: [`--user-data-dir=${join(data, "electron")}`],
      env: { ...process.env, COSCRIBE_APP_DATA_DIR: data, COSCRIBE_SERVER_BIN: "", OPENAI_API_KEY: "", OPENAI_ADMIN_KEY: "" },
      timeout: launchTimeout,
    });
    const window = await app.firstWindow();
    await window.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//, { timeout: launchTimeout });
    if (scenario === "damaged database") {
      await window.getByRole("heading", { name: "Coscribe couldn’t finish starting" }).waitFor();
      assert.equal(readFileSync(db, "utf8"), "damaged database");
    } else {
      const history = window.waitForEvent("websocket", ws => /\/ws\//.test(ws.url()))
        .then(ws => ws.waitForEvent("framereceived", frame => JSON.parse(frame.payload.toString()).type === "history"));
      await window.reload();
      await history;
      await window.getByTitle("Settings", { exact: true }).first().waitFor();
      const desktopIdentity = await app.evaluate(async ({ app }) => {
        const { readFileSync } = await import("node:fs");
        const { join } = await import("node:path");
        const packageJson = JSON.parse(readFileSync(join(app.getAppPath(), "package.json"), "utf8"));
        return { version: app.getVersion(), update_channel: packageJson.coscribeUpdateChannel };
      });
      const serverIdentity = await window.evaluate(async () => {
        const response = await fetch("/api/app-version");
        if (!response.ok) throw Error("Could not read bundled server version");
        return response.json();
      });
      assertPackagedVersion(expected, desktopIdentity, serverIdentity);
      if (scenario === "upgrade") assert.deepEqual(readFileSync(legacyTitle), Buffer.from([255]));
    }
    console.log(`PASS ${scenario} · ${executablePath}`);
  } finally {
    if (app) await app.close();
    rmSync(data, { force: true, recursive: true, maxRetries: 5 });
  }
}
