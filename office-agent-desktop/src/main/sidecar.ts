/**
 * Sidecar process lifecycle -- ported from office-agent-desktop's (Tauri)
 * src-tauri/src/lib.rs (the `Command` block in `run()`'s `setup()`, plus
 * `should_keep_running_in_background` and the `RunEvent::Exit` kill
 * logic).
 */

import { spawn, type ChildProcess, type SpawnOptions } from "node:child_process";
import { lstatSync, readFileSync } from "node:fs";
import { parse as parseDotenv } from "dotenv";
import { appDataDir, appDataSubpath, sandboxDir, serverBin, serverLogFd } from "./paths";

let child: ChildProcess | undefined;
let spawnError: string | null = null;

function failedToSpawn(err: NodeJS.ErrnoException): void {
  // eslint-disable-next-line no-console
  console.error(`[coscribe] failed to start server sidecar: ${err.message}`);
  spawnError = err.code ?? "other";
  child = undefined;
}

/** Node throws, instead of the "error" event, for a program the system refuses or can't read.
 * Uncaught, that would leave no window to say so. */
function spawnServer(bin: string, args: string[], options: SpawnOptions): ChildProcess | undefined {
  try {
    return spawn(bin, args, options);
  } catch (err) {
    failedToSpawn(err as NodeJS.ErrnoException);
    return undefined;
  }
}

/** Starts coscribe-web as a managed sidecar on `port`, pointed at
 * per-user app-data directories rather than coscribe's own cwd-relative
 * defaults -- mirrors the Rust `Command` block exactly: same args, same
 * env vars, same log-file redirection, same self-exit-on-orphan
 * belt-and-suspenders. */
export function startSidecar(port: number, browserHostToken: string, packagedUpdates = false, stableVersion?: string): void {
  const dataDir = appDataDir();
  const logFd = serverLogFd();
  const sandbox = sandboxDir();

  child = spawnServer(
    serverBin(),
    ["--host", "127.0.0.1", "--port", String(port)],
    {
      cwd: dataDir,
      env: {
        ...process.env,
        COSCRIBE_WORKSPACE_ROOT: appDataSubpath("workspace"),
        COSCRIBE_STATE_DIR: appDataSubpath("state"),
        COSCRIBE_SKILLS_DIR: appDataSubpath("skills"),
        COSCRIBE_MEMORY_PATH: appDataSubpath("MEMORY.md"),
        // The sidecar self-exits if this app dies abruptly (crash, dev-
        // watcher restart) -- belt-and-suspenders alongside this app's
        // own before-quit kill below. The explicit PID matters if
        // packaging ever changes; see coscribe/web/app.py's
        // _exit_when_orphaned docstring.
        COSCRIBE_EXIT_WITH_PARENT: "1",
        COSCRIBE_PARENT_PID: String(process.pid),
        // Lets this app's Browser panel take the AI's browser commands
        // (browserAgent.ts); nothing else on the machine knows it.
        COSCRIBE_BROWSER_HOST_TOKEN: browserHostToken,
        COSCRIBE_DESKTOP_UPDATES: packagedUpdates ? "1" : "0",
        COSCRIBE_DESKTOP_UPDATE_VERSION: stableVersion ?? "",
        ...(sandbox ? { COSCRIBE_SANDBOX_DIR: sandbox } : {}),
      },
      stdio: ["ignore", logFd ?? "ignore", logFd ?? "ignore"],
      // Built-in option, no raw CREATE_NO_WINDOW flag needed -- the
      // sidecar is a console binary; without this a console window would
      // flash when this GUI app spawns it on Windows.
      windowsHide: true,
    },
  );

  child?.on("error", failedToSpawn);
}

/** `undefined` distinguishes "spawn() itself failed, there is no child
 * and never will be" from "still running" -- same distinction the Rust
 * watcher thread makes (`None => true` vs `Some(c) => try_wait()`), since
 * conflating them left an earlier version of this logic sitting through
 * the full startup timeout with a misleading "taking longer than
 * expected" message instead of an immediate, accurate failure. */
export function sidecarProcess(): ChildProcess | undefined {
  return child;
}

/** How the server ended, for the start-up report: all null while it runs. */
export function sidecarEnd(): { exitCode: number | null; signal: string | null; spawnError: string | null } {
  return { exitCode: child?.exitCode ?? null, signal: child?.signalCode ?? null, spawnError };
}

/** Killed on exit -- an orphaned server left running after the app quits
 * is exactly the kind of bug that's invisible until someone notices
 * coscribe-server still eating CPU/RAM with no window open. */
export function killSidecar(): void {
  if (child) {
    child.kill();
    child = undefined;
  }
}

/** Whether closing the main window should hide it and keep the sidecar
 * running (true, the shipped default) or let the close proceed as a
 * real quit. User-controlled via the web Settings panel's General tab
 * (`COSCRIBE_BACKGROUND_ON_CLOSE`, written to `.env` the same way every
 * other coscribe setting is) -- read fresh from that file on every
 * close rather than cached at startup, so a setting changed mid-session
 * takes effect at the very next close with no restart needed. Defaults
 * true (unset, missing file, or unparseable all keep today's shipped
 * behavior) -- only an explicit `false` opts out. Uses the `dotenv`
 * package's own `parse()`, not a hand-rolled line parser, for the same
 * reason the Rust side chose `dotenvy` over one: correct quoting
 * semantics for a file the web Settings panel's own `set_key()`-style
 * writer produces. */
function readEnvFile(): Record<string, string> {
  try {
    return parseDotenv(readFileSync(appDataSubpath(".env"), "utf-8"));
  } catch {
    return {};
  }
}

export function savedUiLanguage(): "en" | "zh-CN" {
  return readEnvFile().COSCRIBE_UI_LANGUAGE === "zh-CN" ? "zh-CN" : "en";
}

export function shouldKeepRunningInBackground(): boolean {
  const value = readEnvFile().COSCRIBE_BACKGROUND_ON_CLOSE;
  if (value === undefined) return true;
  return value.trim().toLowerCase() !== "false";
}

/** An absent setting means on; only "false" turns these Sessions settings off. */
function onUnlessFalse(name: string): boolean {
  return readEnvFile()[name]?.trim().toLowerCase() !== "false";
}

/** Flash the taskbar button when coscribe needs the person and the window is not focused. */
export const flashOnAttention = (): boolean => onUnlessFalse("COSCRIBE_FLASH_ON_ATTENTION");
/** Keep the computer from sleeping while a turn runs. */
export const keepAwake = (): boolean => onUnlessFalse("COSCRIBE_KEEP_AWAKE");
/** Keep it awake on battery power too. */
export const keepAwakeOnBattery = (): boolean => onUnlessFalse("COSCRIBE_KEEP_AWAKE_ON_BATTERY");

export type NotificationLevel = "all" | "problems" | "off";

/** Which finished runs get a notification (`COSCRIBE_NOTIFICATIONS`, set
 * in Settings), read fresh each time like the close setting above. */
export function notificationLevel(): NotificationLevel {
  const value = readEnvFile().COSCRIBE_NOTIFICATIONS?.trim().toLowerCase();
  return value === "problems" || value === "off" ? value : "all";
}

/** Unlike the other desktop preferences, do not treat a damaged config as
 * consent to an optional online check. dotenv.parse silently skips malformed
 * records; consume complete assignments/comments, including quoted multiline
 * values written by Settings, and reject ambiguous/valueless update flags. */
function validUpdateFlag(text: string): boolean {
  text = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  if (text.includes("\0")) return false;
  const blank = /[ \t]*(?:#[^\n]*)?(?:\n|$)/y;
  const assignment = /[ \t]*(?:export[ \t]+)?(?:'([^'\n]+)'|([^#=\s'"]+))[ \t]*=[ \t]*(?:'((?:\\[\s\S]|[^'\\])*)'|"((?:\\[\s\S]|[^"\\])*)"|([^\s'"][^\n]*|))[ \t]*(?:#[^\n]*)?(?:\n|$)/y;
  let position = 0, seen = false, enabled = true;
  while (position < text.length) {
    blank.lastIndex = position;
    if (blank.exec(text) && blank.lastIndex > position) {
      position = blank.lastIndex;
      continue;
    }
    assignment.lastIndex = position;
    const match = assignment.exec(text);
    if (!match || assignment.lastIndex <= position) return false;
    position = assignment.lastIndex;
    if ((match[1] ?? match[2]) === "COSCRIBE_UPDATE_CHECK") {
      if (seen) return false;
      seen = true;
      const value = match[3] ?? match[4] ?? match[5]?.replace(/\s+#.*$/, "").trim();
      enabled = value === "true";
    }
  }
  return enabled;
}

/** The update switch is separate from the notification level and read live. */
export function updateCheckEnabled(): boolean {
  try {
    const file = appDataSubpath(".env");
    try {
      if (!lstatSync(file).isFile()) return false;
    } catch (error) {
      // A missing file is fresh-install default on; any other file error
      // (including a missing file after lstat) stays off.
      return (error as NodeJS.ErrnoException).code === "ENOENT";
    }
    return validUpdateFlag(new TextDecoder("utf-8", { fatal: true }).decode(readFileSync(file)));
  } catch {
    return false;
  }
}
