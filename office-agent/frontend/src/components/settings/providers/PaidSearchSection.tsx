import { useCallback, useEffect, useState } from "react";
import { pc } from "../../../lib/providersCopy";
import { getConfig, updateConfig } from "../../../lib/rest";
import { ToggleSwitch } from "../../ToggleSwitch";
import { SettingRow, SettingsSection } from "../SettingRow";

const KEY = "COSCRIBE_PAID_WEB_SEARCH_ENABLED";

async function readSetting(): Promise<boolean> {
  const value = (await getConfig())[KEY];
  if (value !== "true" && value !== "false") throw new Error("Missing paid search setting");
  return value === "true";
}

/** This payment-related setting is saved immediately, and only shows a confirmed server value. */
export function PaidSearchSection() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState(false);

  const read = useCallback(() => {
    void readSetting().then(setEnabled, () => {
      setEnabled(null);
      setError(true);
    }).finally(() => setPending(false));
  }, []);
  useEffect(() => { read(); }, [read]);

  const reload = () => {
    setPending(true);
    setError(false);
    read();
  };

  const change = async () => {
    if (pending || enabled === null) return;
    const next = !enabled;
    setPending(true);
    setError(false);
    try {
      const result = await updateConfig({ [KEY]: String(next) });
      if (Object.keys(result.rejected).length > 0 || result.restart_required) {
        throw new Error("Paid search setting not applied");
      }
      const actual = await readSetting();
      if (actual !== next) throw new Error("Paid search setting not confirmed");
      setEnabled(actual);
    } catch {
      // Losing a reply doesn't tell us whether the server applied the change. Don't
      // falsely claim the old (or new) billing state; let the person read it again.
      setEnabled(null);
      setError(true);
    } finally {
      setPending(false);
    }
  };

  return (
    <SettingsSection title={pc("paidSearchTitle")}>
      <SettingRow
        label={pc("paidSearchSwitch")}
        description={pc("paidSearchDescription")}
        control={enabled === null ? null : (
          <ToggleSwitch label={pc("paidSearchSwitch")} on={enabled} disabled={pending} onClick={() => { void change(); }} />
        )}
      />
      <div className="flex flex-col gap-1 pb-3 text-[13px] leading-snug text-[var(--muted)]">
        <p>{pc("paidSearchDeepSeekPrice")}</p>
        <p>{pc("paidSearchZaiPrice")}</p>
        <p>{pc("paidSearchFetchNote")}</p>
        {pending && <p role="status">{pc("paidSearchChecking")}</p>}
        {error && (
          <p role="alert" className="text-red-500">
            {pc("paidSearchUnknown")}{" "}
            <button type="button" className="underline" onClick={() => { void reload(); }}>{pc("paidSearchRetry")}</button>
          </p>
        )}
      </div>
    </SettingsSection>
  );
}
