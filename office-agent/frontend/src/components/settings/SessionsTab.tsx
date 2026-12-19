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
    <SettingsSection title="Conversations">
      <SettingRows>
        <SettingRow
          label={t("suggestions")}
          description="Show a suggested next prompt in the message box after a reply: Enter sends it, Tab puts it in the box to edit. Suggestions add a little to your usage."
          control={<ToggleSwitch label={t("suggestions")} on={suggestions} onClick={() => onChange(PROMPT_SUGGESTIONS_KEY, suggestions ? "false" : "true")} />}
        />
        <SettingRow
          label={t("agents")}
          description="Let Coscribe hand work to sub-agents that run in the background while you keep chatting. They can use a lot of your usage."
          control={<ToggleSwitch label={t("agents")} on={on(BACKGROUND_AGENTS_KEY)} onClick={() => toggle(BACKGROUND_AGENTS_KEY)} />}
        />
        <SettingRow
          label={t("archive")}
          description="Archive conversations after a period of no activity. A conversation that is open or has work running is never archived, and one you take out of the archive stays out."
          control={
            <SelectMenu
              ariaLabel={t("archive")}
              value={values[ARCHIVE_INACTIVE_DAYS_KEY] ?? ""}
              options={ARCHIVE_INACTIVE_OPTIONS}
              onChange={(v) => onChange(ARCHIVE_INACTIVE_DAYS_KEY, v)}
            />
          }
        />
        {isElectron() && (
          <>
            <SettingRow
              label={t("attention")}
              description="Flash the taskbar button when a reply finishes or Coscribe is waiting for you, and the window isn't in front."
              control={<ToggleSwitch label={t("attention")} on={on(FLASH_ON_ATTENTION_KEY)} onClick={() => toggle(FLASH_ON_ATTENTION_KEY)} />}
            />
            <SettingRow
              label={t("awake")}
              description="Stop your computer from sleeping while a reply is being worked on, so long tasks can finish. The display can still turn off, and closing the laptop lid still sleeps it."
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
