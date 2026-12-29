import { useEffect, useState } from "react";
import { getConfig, getJson, updateConfig } from "../../lib/rest";
import { t } from "../../lib/i18n";
import { ToggleSwitch } from "../ToggleSwitch";
import { SettingRow } from "./SettingRow";
import type { SaveStatus } from "./SettingsModal";

const KEY = "COSCRIBE_UPDATE_CHECK";
const RELEASE_PAGE = "https://github.com/OICWS/Coscribe/releases/tag/";
interface Update { version: string; tag: string; notes: string; url: string }

function availableUpdate(result: unknown): Update | null {
  if (!result || typeof result !== "object") return null;
  const { enabled, update } = result as { enabled?: unknown; update?: unknown };
  if (enabled !== true || !update || typeof update !== "object") return null;
  const { version, tag, notes, url } = update as Partial<Update>;
  if (typeof tag !== "string" || tag.length > 65 ||
      !/^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(tag) ||
      version !== tag.replace(/^v/, "") || typeof notes !== "string" ||
      url !== RELEASE_PAGE + tag) return null;
  return { version, tag, notes, url };
}

/** Saved directly rather than using the settings form's delayed text-field
 * save: the native notice also reads the confirmed switch. No alert offline. */
export function AppUpdateRows({ onStatus }: { onStatus: (status: SaveStatus) => void }) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [update, setUpdate] = useState<Update | null>(null);
  useEffect(() => {
    let live = true;
    void getConfig().then(
      cfg => { if (live) setEnabled(cfg[KEY] == null || cfg[KEY] === "true"); },
      () => undefined,
    );
    return () => { live = false; };
  }, []);
  useEffect(() => {
    if (!enabled || saving) return;
    const controller = new AbortController();
    void getJson<{ enabled: boolean; update: Update | null }>("/api/app-update", controller.signal).then(
      result => {
        if (controller.signal.aborted) return;
        if (result?.enabled === false) setEnabled(false);
        setUpdate(availableUpdate(result));
      },
      () => undefined,
    );
    return () => controller.abort();
  }, [enabled, saving]);

  const change = async () => {
    if (enabled === null || saving) return;
    const next = !enabled;
    setSaving(true);
    setUpdate(null);
    try {
      const result = await updateConfig({ [KEY]: String(next) });
      if (result.rejected[KEY]) {
        onStatus({ text: "saveError", error: true, reason: result.rejected[KEY] });
      } else {
        setEnabled(next);
        onStatus({ text: "saved", error: false });
      }
    } catch {
      onStatus({ text: "saveInterrupted", error: true });
    } finally {
      setSaving(false);
    }
  };

  return <SettingRow label={t("updateCheck")} description={<>
    {t("updateCheckInfo")}
    {enabled && !saving && update && <span className="mt-2 block">
      <span className="font-medium text-[var(--fg)]">{t("desktopUpdateAvailable", { version: update.version })}</span>
      {update.notes && <span className="mt-1 block break-words">{update.notes}</span>}
      <a href={update.url} target="_blank" rel="noreferrer" className="mt-1 block w-fit text-[var(--accent)] underline underline-offset-2">
        {t("desktopReleaseNotes")}
      </a>
    </span>}
  </>} control={
    enabled !== null && <ToggleSwitch label={t("updateCheck")} on={enabled} disabled={saving} onClick={() => void change()} />
  } />;
}
