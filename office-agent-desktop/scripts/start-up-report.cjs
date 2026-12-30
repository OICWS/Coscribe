const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { test } = require("node:test");

const KEY = "sk-proj-Zq81mXw0PlantedKey4471";
const PHRASE = "correct-horse-battery-8812";
const CHAT = "the merger with Halvorsen closes on Friday";
const FILE = "Salaries 2026 Halvorsen.xlsx";
const PLANTED = [KEY, PHRASE, CHAT, FILE, "Halvorsen", "8812", "4471", "Ann"];
// All of it in one text, over several lines, some of which pretend to be part of the log.
const QUOTED = `cannot open C:\\Users\\Ann\\${FILE}: key=${KEY} pass=${PHRASE}
ERROR:${PHRASE}:${CHAT}
Traceback (most recent call last):
  File "C:\\coscribe\\${PHRASE}.py", line 4, in ${KEY}
  File "C:\\coscribe\\Halvorsen.py", line 8812, in x
Halvorsen: ${CHAT}
Traceback (most recent call last):
coscribe.web.app.Halvorsen: ${CHAT}
ERROR:coscribe.web.startup_recovery:App initialization failed (Halvorsen)`;
const CURRENT = `INFO:coscribe.web.app:opened ${QUOTED}
ERROR:coscribe.web.startup_recovery:Startup data initialization failed (DatabaseError)
Traceback (most recent call last):
  File "server_entry.py", line 9, in <module>
  File "C:\\Program Files\\Coscribe\\coscribe\\web\\app.py", line 812, in main
    raise ValueError("${KEY}")
ValueError: ${QUOTED}
`;
const PREVIOUS = `Traceback (most recent call last):
  File "coscribe/web/startup_recovery.py", line 71, in serve_with_recovery
sqlite3.OperationalError: ${CHAT}

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "coscribe/web/startup_recovery.py", line 80, in serve_with_recovery
coscribe.web.startup_recovery.StartupConfigError: ${PHRASE}
ERROR:    [Errno 10048] ${CHAT}
ERROR:    [Errno 10048] ${FILE}
`;

function planted(ctx) {
  const root = mkdtempSync(join(tmpdir(), "coscribe-start-report-"));
  ctx.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(join(root, "logs"));
  writeFileSync(join(root, "logs", "coscribe-server.log"), CURRENT.replaceAll("\n", "\r\n"));
  writeFileSync(join(root, "logs", "coscribe-server.log.old"), PREVIOUS);
  writeFileSync(join(root, ".env"), `COSCRIBE_UI_LANGUAGE='zh-CN'\nOPENAI_API_KEY=${KEY}\n`);
  return root;
}

test("a start-up report names where the start failed and repeats nothing planted in the logs", (ctx) => {
  const { serverNames, startUpReport } = require("../dist/main/startUpReport");
  const root = planted(ctx);
  const start = { result: "exited", exitCode: 3221225781, signal: null, spawnError: null };
  const text = startUpReport(start, "1.2.3", join(root, "logs"), serverNames()).toString("utf8");
  for (const word of PLANTED) {
    assert.ok((CURRENT + PREVIOUS).includes(word), `${word} was not planted`);
    assert.ok(!text.includes(word), `${word} reached the report`);
  }

  const report = JSON.parse(text);
  assert.deepEqual(Object.keys(report), ["format", "created", "coscribe", "system", "start_up", "server_errors"]);
  assert.equal(report.format, "coscribe-problem-report/1");
  assert.equal(report.coscribe, "1.2.3");
  assert.deepEqual(report.start_up, { result: "exited", exit_code: 3221225781, signal: null, spawn_error: null });
  const [current, previous] = report.server_errors;
  assert.equal(current.run, "current");
  const real = { level: "ERROR", logger: "coscribe.web.startup_recovery", at: ["coscribe.web.app:812"], times: 1 };
  assert.deepEqual(
    current.problems.find((problem) => problem.at.length),
    { ...real, errors: ["DatabaseError", "ValueError"] },
  );
  assert.deepEqual([previous.run, previous.problems], ["previous", [
    {
      level: "ERROR", logger: "other",
      errors: ["sqlite3.OperationalError", "coscribe.web.startup_recovery.StartupConfigError"],
      at: ["coscribe.web.startup_recovery:71", "coscribe.web.startup_recovery:80"], times: 1,
    },
    { level: "ERROR", logger: "uvicorn", errors: [], at: [], times: 2 },
  ]]);
});

test("a server that could not be run is reported by the system's code alone", () => {
  const { startUpReport } = require("../dist/main/startUpReport");
  const made = (spawnError, signal = null) => JSON.parse(startUpReport(
    { result: "exited", exitCode: null, signal, spawnError }, "1", join(tmpdir(), "no-such-folder"), { modules: [], classes: [] },
  ));
  assert.equal(made("ENOENT").start_up.spawn_error, "ENOENT");
  assert.equal(made(FILE).start_up.spawn_error, "other");
  assert.equal(made(null, "SIGKILL").start_up.signal, "SIGKILL");
  assert.equal(made(null, FILE).start_up.signal, null);
  assert.deepEqual(made("ENOENT").server_errors, []);
});

test("only its own window reads the report, and what is saved is byte for byte what it shows", async (ctx) => {
  const root = planted(ctx);
  process.env.COSCRIBE_APP_DATA_DIR = root;
  const saved = join(root, "report.json");
  const ipcMain = new EventEmitter();
  const handlers = new Map();
  ipcMain.handle = (channel, handler) => handlers.set(channel, handler);
  const windows = [];
  class BrowserWindow extends EventEmitter {
    webContents = Object.assign(new EventEmitter(), { mainFrame: {}, setWindowOpenHandler() {} });
    constructor() { super(); windows.push(this); }
    isDestroyed() { return false; }
    removeMenu() {}
    focus() {}
    loadFile(path) { this.path = path; return Promise.resolve(); }
  }
  let choice = { canceled: true, filePath: "" };
  require.cache[require.resolve("electron")] = { exports: {
    app: { getVersion: () => "1.2.3", getPath: () => root, getAppPath: () => join(__dirname, "..") },
    BrowserWindow, ipcMain, dialog: { showSaveDialog: async () => choice },
  } };
  const { registerStartUpReportHandlers, setStartUpFailure } = require("../dist/main/startUpReportWindow");
  const { setUiLanguage } = require("../dist/main/uiLanguage");
  const main = new BrowserWindow();
  registerStartUpReportHandlers(main, "preload.js");
  const from = (win, frame = win.webContents.mainFrame) => ({ sender: win.webContents, senderFrame: frame });
  const open = (event) => ipcMain.emit("start-up-report:open", event);
  const label = (event) => handlers.get("start-up-report:label")(event);
  const read = (event) => handlers.get("start-up-report:read")(event);
  const save = (event) => handlers.get("start-up-report:save")(event);

  open(from(main));
  assert.equal(windows.length, 1, "nothing opens while Coscribe itself is open");
  assert.equal(label(from(main)), null);
  setStartUpFailure("exited");
  open(from(main, {}));
  assert.equal(windows.length, 1, "a frame inside the page opens nothing");
  assert.equal(label(from(main)), "Save a problem report…");
  setUiLanguage("zh-CN");
  assert.equal(label(from(main)), "保存问题报告…");
  open(from(main));
  open(from(main));
  assert.equal(windows.length, 2);
  const own = windows[1];
  assert.ok(readFileSync(own.path, "utf8").includes("startUpReport"));

  assert.equal(read(from(main)), null);
  assert.equal(await save(from(main)), "failed");
  const words = read(from(own));
  assert.equal(words.save, "保存报告");
  // The log moving on must not change what the person has already read.
  writeFileSync(join(root, "logs", "coscribe-server.log"), "ERROR:coscribe.web.app:later\n");
  assert.equal(await save(from(own)), "cancelled");
  choice = { canceled: false, filePath: saved };
  assert.equal(await save(from(own)), "saved");
  assert.deepEqual(readFileSync(saved), Buffer.from(words.file, "utf8"));
  choice = { canceled: false, filePath: join(root, "missing", "report.json") };
  assert.equal(await save(from(own)), "failed");
});
