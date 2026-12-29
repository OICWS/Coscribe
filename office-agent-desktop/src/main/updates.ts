import { readFileSync } from "node:fs";
import { join } from "node:path";
import { app, Notification, shell } from "electron";
import { notificationLevel, updateCheckEnabled } from "./sidecar";
import { t } from "./uiLanguage";
import type { UiPreferences } from "./uiPreferences";

const KEY = "coscribe.updateNotifiedVersions";
const RELEASE_PAGE = "https://github.com/OICWS/Coscribe/releases/tag/";
interface Release {
  version: string;
  tag: string;
  notes: string;
  url: string;
}

function releaseFromStatus(status: unknown): Release | null {
  if (!status || typeof status !== "object") return null;
  const { enabled, update } = status as { enabled?: unknown; update?: unknown };
  if (enabled !== true || !update || typeof update !== "object") return null;
  const { version, tag, notes, url } = update as Partial<Release>;
  if (typeof tag !== "string" || tag.length > 65 ||
      !/^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(tag) ||
      version !== tag.replace(/^v/, "") || typeof notes !== "string" ||
      url !== RELEASE_PAGE + tag) return null;
  return { version, tag, notes, url };
}

function seen(prefs: UiPreferences): Set<string> {
  try {
    const raw: unknown = JSON.parse(prefs.read(KEY) ?? "[]");
    return new Set(Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : []);
  } catch {
    return new Set();
  }
}

interface NoticeDeps {
  readStatus(): Promise<unknown>;
  enabled(): boolean;
  notificationsEnabled(): boolean;
  show(release: Release, shown: () => void): void;
}

/** One startup attempt, using the server's cached public check. The saved
 * switch and notification level are checked again before showing anything. */
export async function offerUpdate(prefs: UiPreferences, deps: NoticeDeps): Promise<void> {
  try {
    if (!deps.enabled()) return;
    const release = releaseFromStatus(await deps.readStatus());
    if (!release || !deps.enabled() || !deps.notificationsEnabled() || seen(prefs).has(release.version)) return;
    deps.show(release, () => {
      const versions = seen(prefs);
      versions.add(release.version);
      prefs.write(KEY, JSON.stringify([...versions]));
    });
  } catch {
    // An optional notice never interferes with startup, even offline or on an unsupported OS.
  }
}

/** Return eligibility only for explicit stable metadata and matching desktop version. */
export function stableBundleVersion(): string | undefined {
  try {
    const manifest = JSON.parse(readFileSync(join(app.getAppPath(), "package.json"), "utf8"));
    const version = app.getVersion();
    if (manifest.coscribeUpdateChannel === "stable" && manifest.version === version &&
        /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(version)) return version;
  } catch { /* missing or unreadable metadata is unknown */ }
  return undefined;
}

export async function checkForDesktopUpdate(port: number, prefs: UiPreferences): Promise<void> {
  await offerUpdate(prefs, {
    enabled: updateCheckEnabled,
    notificationsEnabled: () => notificationLevel() !== "off" && Notification.isSupported(),
    async readStatus() {
      const response = await fetch(`http://127.0.0.1:${port}/api/app-update`, { signal: AbortSignal.timeout(6000) });
      return response.ok ? response.json() : null;
    },
    show(release, shown) {
      const notification = new Notification({
        title: `${t("updateAvailable")} ${release.version}`,
        body: release.notes.replace(/\s+/g, " ").slice(0, 400) || t("updateDetails"),
        silent: true,
      });
      notification.once("show", shown);
      notification.on("click", () => { void shell.openExternal(release.url).catch(() => undefined); });
      notification.show();
    },
  });
}
