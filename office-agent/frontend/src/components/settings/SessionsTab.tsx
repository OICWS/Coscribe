import { t } from "../../lib/i18n";
import { ToggleSwitch } from "../ToggleSwitch";
import { isElectron } from "../../lib/electron";
import {
  ARCHIVE_INACTIVE_DAYS_KEY,
  ARCHIVE_INACTIVE_OPTIONS,
  BACKGROUND_AGENTS_KEY,
  FLASH_ON_ATTENTION_KEY,
  KEEP_AWAKE_KEY,
  KEEP_AWAKE_ON_BATTERY_KEY,
  PROMPT_SUGGESTIONS_KEY,
} from "./fields";
import { SelectMenu } from "../SelectMenu";
import { SettingRow, SettingRows, SettingsSection } from "./SettingRow";

interface SessionsTabProps {
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
}

export function SessionsTab({ values, onChange }: SessionsTabProps) {
  const on = (key: string) => values[key] !== "false";
  const toggle = (key: string) => onChange(key, on(key) ? "false" : "true");
  const suggestions = on(PROMPT_SUGGESTIONS_KEY);
  return (
    <SettingsSection title={t("conversations")}>
      <SettingRows>
        <SettingRow
          label={t("suggestions")}
          description={t("suggestionsInfo")}
          control={<ToggleSwitch label={t("suggestions")} on={suggestions} onClick={() => onChange(PROMPT_SUGGESTIONS_KEY, suggestions ? "false" : "true")} />}
        />
        <SettingRow
          label={t("agents")}
          description={t("agentsInfo")}
          control={<ToggleSwitch label={t("agents")} on={on(BACKGROUND_AGENTS_KEY)} onClick={() => toggle(BACKGROUND_AGENTS_KEY)} />}
        />
        <SettingRow
          label={t("archive")}
          description={t("archiveInfo")}
          control={
            <SelectMenu
              ariaLabel={t("archive")}
              value={values[ARCHIVE_INACTIVE_DAYS_KEY] ?? ""}
              options={ARCHIVE_INACTIVE_OPTIONS.map((value) => ({
                value, label: value ? t("archiveAfter", { count: Number(value) }) : t("never"),
              }))}
              onChange={(v) => onChange(ARCHIVE_INACTIVE_DAYS_KEY, v)}
            />
          }
        />
        {isElectron() && (
          <>
            <SettingRow
              label={t("attention")}
              description={t("attentionInfo")}
              control={<ToggleSwitch label={t("attention")} on={on(FLASH_ON_ATTENTION_KEY)} onClick={() => toggle(FLASH_ON_ATTENTION_KEY)} />}
            />
            <SettingRow
              label={t("awake")}
              description={t("awakeInfo")}
              control={<ToggleSwitch label={t("awake")} on={on(KEEP_AWAKE_KEY)} onClick={() => toggle(KEEP_AWAKE_KEY)} />}
            />
            {on(KEEP_AWAKE_KEY) && (
              <SettingRow
                label={t("battery")}
                control={<ToggleSwitch label={t("battery")} on={on(KEEP_AWAKE_ON_BATTERY_KEY)} onClick={() => toggle(KEEP_AWAKE_ON_BATTERY_KEY)} />}
              />
            )}
          </>
        )}
      </SettingRows>
    </SettingsSection>
  );
}
