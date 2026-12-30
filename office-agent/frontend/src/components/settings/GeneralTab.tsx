import type { SaveStatus } from "./SettingsModal";
import { t, Trans, type MessageKey } from "../../lib/i18n";
import { setAppearance, useAppearance } from "../../lib/appearance";
import { setInterfaceZoom, supportsInterfaceZoom, useInterfaceZoom, ZOOM_PRESETS } from "../../lib/interfaceZoom";
import { isDesktop } from "../../lib/desktop";
import { permissionOption } from "../../lib/permissionModes";
import { useConfiguredModels } from "../../lib/useConfiguredModels";
import { ChevronRightIcon, MonitorIcon, MoonIcon, SunIcon } from "../icons";
import { ToggleSwitch } from "../ToggleSwitch";
import { ALLOW_BYPASS_KEY, BACKGROUND_ON_CLOSE_KEY, NOTIFICATION_LEVELS, NOTIFICATIONS_KEY, DEFAULT_MODEL_KEY, PERMISSION_MODE_KEY, PERMISSION_MODES, USER_NAME_KEY } from "./fields";
import { GlobalInstructionsSection } from "./GlobalInstructionsSection";
import { SessionsTab } from "./SessionsTab";
import { ProxySection } from "./ProxySection";
import { SegmentedControl } from "./SegmentedControl";
import { SelectMenu } from "../SelectMenu";
import { ProblemReportButton } from "../problemReport";
import { AppVersionRow } from "./AppVersionRow";
import { AppUpdateRows } from "./AppUpdateRows";
import { SettingRow, SettingRows, SettingsSection, fieldClass, secondaryButtonClass } from "./SettingRow";

interface GeneralTabProps {
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  /** Shows a save's result where the rest of Settings shows its own. */
  onStatus: (status: SaveStatus) => void;
}

type PermissionMode = (typeof PERMISSION_MODES)[number];

function DefaultModelSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const models = useConfiguredModels();
  const options = value && !models.includes(value) ? [value, ...models] : models;
  return (
    <SelectMenu
      ariaLabel={t("defaultModel")}
      value={value}
      placeholder={t("setProvider")}
      options={options.map((model) => ({
        value: model,
        label: `${model.split(":").slice(1).join(":")} · ${model.split(":")[0]}`,
      }))}
      onChange={onChange}
    />
  );
}

function currentPermissionMode(raw: string | undefined): PermissionMode {
  return PERMISSION_MODES.find((mode) => mode === raw) ?? "auto";
}

const THEMES = [
  { value: "system", label: <MonitorIcon className="h-4 w-4" />, title: "matchSystem" },
  { value: "light", label: <SunIcon className="h-4 w-4" />, title: "light" },
  { value: "dark", label: <MoonIcon className="h-4 w-4" />, title: "dark" },
] as const;

const INTERFACE_FONTS = [
  { value: "inter", label: "interFont" },
  { value: "default", label: "defaultFont" },
  { value: "system", label: "system" },
] as const;

const MOTION = [
  { value: "system", label: "motionSystem" },
  { value: "reduced", label: "reduced" },
] as const;

const CONVERSATION_VIEWS = [
  { value: "detailed", label: "detailed" },
  { value: "simple", label: "simple" },
] as const;

function choices<T extends string>(options: readonly { value: T; label: MessageKey }[]) {
  return options.map(({ value, label }) => ({ value, label: t(label) }));
}

const PANEL_LAYOUTS = [
  { value: "flexible", label: "flexibleLayout" },
  { value: "tabbed", label: "tabbedLayout" },
] as const;

function ZoomSetting() {
  const zoom = useInterfaceZoom();
  // Keyboard zoom steps can land between the menu's presets.
  const levels = ZOOM_PRESETS.includes(zoom) ? ZOOM_PRESETS : [...ZOOM_PRESETS, zoom].sort((a, b) => a - b);
  return (
    <SettingRow
      label={t("interfaceZoom")}
      description={t("zoomInfo")}
      control={<SelectMenu ariaLabel={t("interfaceZoom")} value={zoom} menuSize={{ width: 200, height: 440 }}
        options={levels.map((value) => ({ value, label: `${value}%` }))} onChange={setInterfaceZoom} />}
    />
  );
}

function AppearanceSection({ onStatus }: Pick<GeneralTabProps, "onStatus">) {
  const appearance = useAppearance();
  return (
    <SettingsSection title={t("appearance")}>
      <SettingRows>
        <SettingRow
          label={t("appLanguage")}
          description={t("appLanguageInfo")}
          control={
            <SelectMenu
              ariaLabel={t("appLanguage")}
              value={appearance.uiLanguage}
              options={[{ value: "en", label: t("english") }, { value: "zh-CN", label: t("simplifiedChinese") }]}
              onChange={(lang) => void setAppearance("uiLanguage", lang).then(
                () => onStatus({ text: "saved", error: false }),
                () => onStatus({ text: "languageError", error: true }),
              )}
            />
          }
        />
        {supportsInterfaceZoom() && <ZoomSetting />}
        <SettingRow
          label={t("theme")}
          control={
            <SegmentedControl
              value={appearance.theme}
              options={THEMES.map((theme) => ({ ...theme, title: t(theme.title) }))}
              onChange={(v) => void setAppearance("theme", v)}
            />
          }
        />
        <SettingRow
          label={t("font")}
          description={t("fontInfo")}
          control={<SelectMenu ariaLabel={t("font")} value={appearance.interfaceFont} options={choices(INTERFACE_FONTS)} onChange={(v) => void setAppearance("interfaceFont", v)} />}
        />
        <SettingRow
          label={t("motion")}
          description={t("motionInfo")}
          control={<SelectMenu ariaLabel={t("motion")} value={appearance.motion} options={choices(MOTION)} onChange={(v) => void setAppearance("motion", v)} />}
        />
        <SettingRow
          label={t("view")}
          description={t("viewInfo")}
          control={<SegmentedControl value={appearance.conversationView} options={choices(CONVERSATION_VIEWS)} onChange={(v) => void setAppearance("conversationView", v)} />}
        />
        <SettingRow
          label={t("panelLayout")}
          description={t("layoutInfo")}
          control={<SegmentedControl value={appearance.panelLayout} options={choices(PANEL_LAYOUTS)} onChange={(v) => void setAppearance("panelLayout", v)} />}
        />
      </SettingRows>
    </SettingsSection>
  );
}

function ProfileSection({ values, onChange }: Omit<GeneralTabProps, "onStatus">) {
  return (
    <SettingsSection title={t("profile")}>
      <SettingRows>
        <SettingRow
          label={t("profileName")}
          description={t("nameInfo")}
          control={
            <input
              aria-label={t("yourName")}
              className={`${fieldClass} w-48`}
              value={values[USER_NAME_KEY] ?? ""}
              placeholder={t("yourName")}
              onChange={(e) => onChange(USER_NAME_KEY, e.target.value)}
            />
          }
        />
      </SettingRows>
    </SettingsSection>
  );
}

function HelpSection() {
  return (
    <SettingsSection title={t("help")}>
      <SettingRows>
        <SettingRow
          label={t("problemReport")}
          description={t("problemReportInfo")}
          control={<ProblemReportButton check className={secondaryButtonClass} />}
        />
      </SettingRows>
    </SettingsSection>
  );
}

export function GeneralTab({ values, onChange, onStatus }: GeneralTabProps) {
  const { uiLanguage } = useAppearance();
  const modeProps = {
    value: currentPermissionMode(values[PERMISSION_MODE_KEY]),
    options: PERMISSION_MODES.map(permissionOption),
    onChange: (value: PermissionMode) => onChange(PERMISSION_MODE_KEY, value),
  };
  return (
    <div className="flex flex-col gap-10">
      <ProfileSection values={values} onChange={onChange} />

      <AppearanceSection onStatus={onStatus} />

      <SettingsSection title={t("model")}>
        <SettingRows>
          <SettingRow
            label={t("defaultModel")}
            description={t("defaultModelInfo")}
            control={<DefaultModelSelect value={values[DEFAULT_MODEL_KEY] ?? ""} onChange={(v) => onChange(DEFAULT_MODEL_KEY, v)} />}
          />
          <SettingRow
            label={t("defaultMode")}
            description={t("modeInfo")}
            control={uiLanguage === "zh-CN"
              ? <SelectMenu ariaLabel={t("defaultMode")} {...modeProps} />
              : <SegmentedControl {...modeProps} />}
          />
          <SettingRow
            label={t("bypass")}
            description={
              <Trans id="bypassInfo" values={{ link: (
                <a href="https://github.com/OICWS/Coscribe/blob/main/SECURITY.md#what-the-project-does-and-does-not-promise"
                  target="_blank" rel="noreferrer" className="text-[var(--accent)] underline underline-offset-2">
                  {t("safetyLink")}
                </a>
              ) }} />
            }
            control={
              <ToggleSwitch
                label={t("bypass")}
                on={values[ALLOW_BYPASS_KEY] === "true"}
                onClick={() => onChange(ALLOW_BYPASS_KEY, values[ALLOW_BYPASS_KEY] === "true" ? "false" : "true")}
              />
            }
          />
        </SettingRows>
      </SettingsSection>

      <SessionsTab values={values} onChange={onChange} />

      <SettingsSection title={t("instructionsTitle")}>
        <GlobalInstructionsSection active onStatus={onStatus} />
      </SettingsSection>

      <SettingsSection title={t("desktopApp")}>
        <SettingRows>
          {isDesktop() && <><AppVersionRow /><AppUpdateRows onStatus={onStatus} /></>}
          <SettingRow
            label={t("background")}
            description={t("backgroundInfo")}
            control={
              <ToggleSwitch
                label={t("background")}
                on={values[BACKGROUND_ON_CLOSE_KEY] !== "false"}
                onClick={() => onChange(BACKGROUND_ON_CLOSE_KEY, values[BACKGROUND_ON_CLOSE_KEY] === "false" ? "true" : "false")}
              />
            }
          />
          <SettingRow
            label={t("notifications")}
            description={t("notificationsInfo")}
            control={
              <SegmentedControl
                value={NOTIFICATION_LEVELS.find((level) => level.value === values[NOTIFICATIONS_KEY])?.value ?? "all"}
                options={choices(NOTIFICATION_LEVELS)}
                onChange={(v) => onChange(NOTIFICATIONS_KEY, v)}
              />
            }
          />
        </SettingRows>
      </SettingsSection>

      <HelpSection />

      <details className="group" open={uiLanguage === "en"}>
        <summary className="hidden w-fit cursor-pointer list-none items-center gap-2 pb-3 text-[17px] font-semibold [&:lang(zh)]:flex">
          <ChevronRightIcon className="h-4 w-4 group-open:rotate-90" />
          {t("advanced")}
          <span className="zh-hint text-sm font-normal group-open:hidden">{t("proxy")}</span>
        </summary>
        <ProxySection />
      </details>
    </div>
  );
}
