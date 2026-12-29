import { useEffect, useState } from "react";
import { getJson } from "../../lib/rest";
import { t } from "../../lib/i18n";
import { SettingRow } from "./SettingRow";

/** Read the running server, not a frontend build constant or the version of a plugin. */
export function AppVersionRow() {
  const [version, setVersion] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void getJson<{ version: string }>("/api/app-version", controller.signal).then(
      result => { if (!controller.signal.aborted && typeof result.version === "string") setVersion(result.version); },
      () => undefined,
    );
    return () => controller.abort();
  }, []);
  return <SettingRow label={t("appVersion")} control={<span className="text-sm text-[var(--fg)]">{version ?? "—"}</span>} />;
}
