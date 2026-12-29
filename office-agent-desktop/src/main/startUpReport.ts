/**
 * The problem report of a start that failed (decision 0102). The server makes the report in every
 * other case (`web/problem_report.py`); here it is not running, or not far enough to make one. The
 * file has the same form and the same rule: no text of a log line, an error or a path, only numbers
 * and names that Coscribe, Python or the system define.
 */

import { closeSync, fstatSync, openSync, readFileSync, readSync } from "node:fs";
import { arch, constants, release, version } from "node:os";
import { join } from "node:path";
import { getSystemErrorMap } from "node:util";

const LOG_BYTES = 2_000_000;
const LINE_CHARS = 1000;
const PROBLEMS_KEPT = 20;
const PLACES_KEPT = 12;

const HEADER = /^(DEBUG|INFO|WARNING|ERROR|CRITICAL):(?:([^:\s]+):|\s)/;
const FRAME = /^.*[\\/"](coscribe\w*(?:[\\/]\w+)*)\.py", line (\d{1,6})\b/;
const RAISED = /^([A-Za-z_][\w.]*)(?::|$)/;
// Python draws the members of an exception group behind a margin, each under a numbered rule.
const GROUP_MARGIN = /^\s*[|+] ?/;
const GROUP_MEMBER = /^\s*\+[-+]+ \d+ -+$/;
// startup_recovery.py logs the type alone, because the message can hold a path.
const RECOVERED = /^ERROR:coscribe\.web\.startup_recovery:(?:App|Startup data) initialization failed \((\w+)\)$/;

const PYTHON_ERRORS = `
  ArithmeticError AssertionError AttributeError BaseException BaseExceptionGroup BlockingIOError
  BrokenPipeError BufferError ChildProcessError ConnectionAbortedError ConnectionError
  ConnectionRefusedError ConnectionResetError EOFError Exception ExceptionGroup FileExistsError
  FileNotFoundError FloatingPointError GeneratorExit ImportError IndentationError IndexError
  InterruptedError IsADirectoryError KeyError KeyboardInterrupt LookupError MemoryError
  ModuleNotFoundError NameError NotADirectoryError NotImplementedError OSError OverflowError
  PermissionError ProcessLookupError RecursionError ReferenceError RuntimeError StopAsyncIteration
  StopIteration SyntaxError SystemError SystemExit TabError TimeoutError TypeError UnboundLocalError
  UnicodeDecodeError UnicodeEncodeError UnicodeError UnicodeTranslateError ValueError
  ZeroDivisionError json.decoder.JSONDecodeError pydantic_core._pydantic_core.ValidationError
  pydantic_settings.exceptions.SettingsError sqlite3.DatabaseError sqlite3.IntegrityError
  sqlite3.NotSupportedError sqlite3.OperationalError`.trim().split(/\s+/);
const OTHER_LOGGERS = new Set(["uvicorn", "uvicorn.error", "uvicorn.asgi", "asyncio"]);
const SYSTEMS: Partial<Record<NodeJS.Platform, string>> = { win32: "Windows", darwin: "Darwin", linux: "Linux" };

export interface ServerNames {
  modules: string[];
  classes: string[];
}

/** How the start ended. "recovery" is a server that runs but serves only its recovery page. */
export interface StartUp {
  result: "exited" | "timeout" | "recovery";
  exitCode: number | null;
  signal: string | null;
  /** Node's code when the server program could not be run at all. */
  spawnError: string | null;
}

interface Problem {
  level: string;
  logger: string;
  errors: string[];
  at: string[];
}

export function serverNames(): ServerNames {
  return JSON.parse(readFileSync(join(__dirname, "server-names.json"), "utf8")) as ServerNames;
}

export function problemsIn(log: string, names: ServerNames): (Problem & { times: number })[] {
  const modules = new Set(names.modules);
  const errors = new Set([...PYTHON_ERRORS, ...names.classes]);
  const shortNames = new Set([...errors].map((name) => name.slice(name.lastIndexOf(".") + 1)));
  const seen = new Map<string, number>();
  let entry: Problem | undefined;
  let raising = false;

  const close = () => {
    if (!entry || (entry.level !== "ERROR" && entry.level !== "CRITICAL" && entry.errors.length === 0)) return;
    const key = JSON.stringify({ ...entry, at: entry.at.slice(-PLACES_KEPT) });
    const times = seen.get(key) ?? 0;
    // Moved to the end: the same error again is a recent one.
    seen.delete(key);
    seen.set(key, times + 1);
  };

  for (const whole of log.split(/\r?\n/)) {
    const raw = whole.slice(0, LINE_CHARS);
    const header = HEADER.exec(raw);
    if (header) {
      close();
      const [, level = "", name = "uvicorn"] = header;
      const recovered = RECOVERED.exec(raw)?.[1];
      entry = {
        level,
        logger: modules.has(name) || OTHER_LOGGERS.has(name) ? name : "other",
        errors: recovered === undefined ? [] : [shortNames.has(recovered) ? recovered : "other"],
        at: [],
      };
      raising = false;
      continue;
    }
    if (entry && GROUP_MEMBER.test(raw)) {
      raising = true;
      continue;
    }
    const line = /^[ |+]/.test(raw) ? raw.replace(GROUP_MARGIN, "") : raw;
    if (line.includes("Traceback (most recent call last):")) {
      entry ??= { level: "ERROR", logger: "other", errors: [], at: [] };
      raising = true;
      continue;
    }
    if (!raising || !entry) continue;
    const frame = FRAME.exec(line);
    if (frame) {
      const module = (frame[1] ?? "").replace(/[\\/]/g, ".");
      if (modules.has(module)) entry.at.push(`${module}:${frame[2]}`);
      continue;
    }
    const raised = RAISED.exec(line)?.[1];
    if (raised !== undefined) {
      entry.errors.push(errors.has(raised) ? raised : "other");
      raising = false;
    }
  }
  close();
  return [...seen].slice(-PROBLEMS_KEPT).map(([key, times]) => ({ ...(JSON.parse(key) as Problem), times }));
}

function serverErrors(logsDir: string, names: ServerNames) {
  const runs = [];
  for (const [run, name] of [["current", "coscribe-server.log"], ["previous", "coscribe-server.log.old"]] as const) {
    let fd: number | undefined;
    try {
      fd = openSync(join(logsDir, name), "r");
      const { size, mtime } = fstatSync(fd);
      const tail = Buffer.alloc(Math.min(size, LOG_BYTES));
      const read = readSync(fd, tail, 0, tail.length, size - tail.length);
      runs.push({
        run,
        last_written: seconds(mtime),
        problems: problemsIn(tail.toString("utf8", 0, read), names),
      });
    } catch {
      // No log of that run, or one that can't be read.
    } finally {
      if (fd !== undefined) closeSync(fd);
    }
  }
  return runs;
}

const seconds = (date: Date) => date.toISOString().replace(/\.\d+Z$/, "+00:00");

/** The whole file. The window shows these bytes and saves these bytes. */
export function startUpReport(start: StartUp, coscribe: string, logsDir: string, names: ServerNames): Buffer {
  const spawnErrors = new Set([...getSystemErrorMap().values()].map(([code]) => code));
  const report = {
    format: "coscribe-problem-report/1",
    created: seconds(new Date()),
    coscribe,
    system: {
      name: SYSTEMS[process.platform] ?? "other",
      release: release(),
      version: version(),
      machine: arch(),
    },
    start_up: {
      result: start.result,
      exit_code: start.exitCode,
      signal: start.signal !== null && start.signal in constants.signals ? start.signal : null,
      spawn_error: start.spawnError === null || spawnErrors.has(start.spawnError) ? start.spawnError : "other",
    },
    server_errors: serverErrors(logsDir, names),
  };
  return Buffer.from(JSON.stringify(report, null, 2) + "\n", "utf8");
}
