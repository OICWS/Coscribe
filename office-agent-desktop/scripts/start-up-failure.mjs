// The start-up report in the real app, with a server that can't be run, one that stops at once and
// one that serves its recovery page. smoke.mjs runs it.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const PLANTED = ["sk-proj-Zq81mXw0PlantedKey4471", "correct-horse-battery-8812", "Salaries 2026 Halvorsen.xlsx"];
const TIMEOUT = 120_000;

export async function checkStartUpReport(launch, shots) {
  for (const [name, language] of [["refused", "en"], ["exited", "zh-CN"], ["recovery", "zh-CN"]]) {
    const data = mkdtempSync(join(tmpdir(), "coscribe-start-up-"));
    // Not a program: Windows refuses the file itself, Linux a path that goes through it.
    const file = join(data, "server.exe");
    writeFileSync(file, "not a program");
    const refused = process.platform === "win32" ? file : join(file, "server");
    // Node refuses the server's arguments, so it stops at once.
    const server = { refused, exited: process.execPath }[name];
    let app;
    try {
      writeFileSync(join(data, ".env"), `COSCRIBE_UI_LANGUAGE='${language}'\nCOSCRIBE_BACKGROUND_ON_CLOSE=false\n`);
      mkdirSync(join(data, "logs"));
      writeFileSync(join(data, "logs", "coscribe-server.log"), `ERROR:coscribe.web.app:${PLANTED.join(" ")}\n`);
      mkdirSync(join(data, "state", "chats"), { recursive: true });
      writeFileSync(join(data, "state", "chats", "runtime_lg_checkpoints.sqlite"), PLANTED.join(" ").repeat(9));
      app = await launch({ COSCRIBE_APP_DATA_DIR: data, ...(server ? { COSCRIBE_SERVER_BIN: server } : {}) });
      const main = await app.firstWindow();
      const button = main.getByRole("button", { name: language === "en" ? "Save a problem report…" : "保存问题报告…" });
      await button.waitFor({ timeout: TIMEOUT });
      if (shots) await main.screenshot({ path: join(shots, `${name}-main.png`) });

      const opened = app.waitForEvent("window");
      await button.click();
      const report = await opened;
      const shown = report.locator("#file");
      await report.locator("#file:not(:empty)").waitFor();
      if (shots) await report.screenshot({ path: join(shots, `${name}-report.png`) });
      const text = await shown.evaluate((node) => node.textContent);
      for (const planted of PLANTED) assert.ok(!text.includes(planted), `${planted} reached the report`);
      const { start_up: start, server_errors: runs } = JSON.parse(text);
      assert.equal(start.result, name === "refused" ? "exited" : name);
      if (name === "refused") assert.match(start.spawn_error, /^[A-Z]+$/);
      else if (name === "exited") assert.notEqual(start.exit_code ?? 0, 0);
      else assert.deepEqual(runs[0].problems.map((problem) => problem.errors), [["DatabaseError"]]);
      assert.equal(runs[1].problems.length, 1, "the run before this one is in the report");

      const path = join(data, "saved.json");
      await app.evaluate(({ dialog }, filePath) => {
        dialog.showSaveDialog = async () => ({ canceled: false, filePath });
      }, path);
      await report.locator("#save").click();
      await report.locator("#result:not(:empty)").waitFor();
      assert.deepEqual(readFileSync(path), Buffer.from(text, "utf8"));
      const closed = report.waitForEvent("close");
      await report.locator("#close").click();
      await closed;
    } finally {
      if (app) await app.close();
      rmSync(data, { force: true, recursive: true, maxRetries: 5 });
    }
  }
}
