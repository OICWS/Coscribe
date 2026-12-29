import { setAppearance, useAppearance } from "../../lib/appearance";
import { setInterfaceZoom, supportsInterfaceZoom, useInterfaceZoom, ZOOM_PRESETS } from "../../lib/interfaceZoom";
import { useConfiguredModels } from "../../lib/useConfiguredModels";
import { MonitorIcon, MoonIcon, SunIcon } from "../icons";
import { ToggleSwitch } from "../ToggleSwitch";
import { ALLOW_BYPASS_KEY, BACKGROUND_ON_CLOSE_KEY, NOTIFICATION_LEVELS, NOTIFICATIONS_KEY, GENERAL_FIELDS, PERMISSION_MODE_KEY, PERMISSION_MODES, USER_NAME_KEY } from "./fields";
import { GlobalInstructionsSection } from "./GlobalInstructionsSection";
import { SessionsTab } from "./SessionsTab";
import { ProxySection } from "./ProxySection";
import { SegmentedControl } from "./SegmentedControl";
import { SelectMenu } from "../SelectMenu";
import { SettingRow, SettingRows, SettingsSection, fieldClass } from "./SettingRow";

interface GeneralTabProps {
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  /** Shows a save's result where the rest of Settings shows its own. */
  onStatus: (status: { text: string; error: boolean }) => void;
}

type PermissionMode = (typeof PERMISSION_MODES)[number]["value"];

const DEFAULT_MODEL_KEY = "COSCRIBE_DEFAULT_MODEL";

function DefaultModelSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const models = useConfiguredModels();
  const options = value && !models.includes(value) ? [value, ...models] : models;
  return (
    <SelectMenu
      ariaLabel="Default model"
      value={value}
      placeholder="Set up a provider first"
      options={options.map((model) => ({
        value: model,
        label: `${model.split(":").slice(1).join(":")} · ${model.split(":")[0]}`,
      }))}
      onChange={onChange}
    />
  );
}

function currentPermissionMode(raw: string | undefined): PermissionMode {
  return PERMISSION_MODES.find((mode) => mode.value === raw)?.value ?? "auto";
}

const THEMES = [
  { value: "system", label: <MonitorIcon className="h-4 w-4" />, title: "Match the system" },
  { value: "light", label: <SunIcon className="h-4 w-4" />, title: "Light" },
  { value: "dark", label: <MoonIcon className="h-4 w-4" />, title: "Dark" },
] as const;

const INTERFACE_FONTS = [
  { value: "inter", label: "Inter", title: "Inter" },
  { value: "default", label: "Figtree", title: "Figtree" },
  { value: "simplified-chinese", label: "Figtree + Simplified Chinese", title: "Figtree with Simplified Chinese fallback" },
  { value: "system", label: "System", title: "The system's own font" },
  { value: "dyslexic", label: "OpenDyslexic", title: "OpenDyslexic" },
] as const;

const MOTION = [
  { value: "system", label: "System" },
  { value: "reduced", label: "Reduced" },
] as const;

const CONVERSATION_VIEWS = [
  { value: "detailed", label: "Detailed" },
  { value: "simple", label: "Simple" },
] as const;

const PANEL_LAYOUTS = [
  { value: "flexible", label: "Flexible" },
  { value: "tabbed", label: "Tabbed" },
] as const;

function ZoomSetting() {
  const zoom = useInterfaceZoom();
  // Keyboard zoom steps can land between the menu's presets.
  const levels = ZOOM_PRESETS.includes(zoom) ? ZOOM_PRESETS : [...ZOOM_PRESETS, zoom].sort((a, b) => a - b);
  return (
    <SettingRow
      label="Zoom"
      description="Hold Ctrl and scroll to zoom. Press Ctrl+0 to return to 100%."
      control={<SelectMenu ariaLabel="Zoom" value={zoom} menuSize={{ width: 200, height: 440 }}
        options={levels.map((value) => ({ value, label: `${value}%` }))} onChange={setInterfaceZoom} />}
    />
  );
}

/** Applied the moment it's picked, not with Save. */
function AppearanceSection() {
  const appearance = useAppearance();
  return (
    <SettingsSection title="Appearance">
      <SettingRows>
        <SettingRow label="Theme" control={<SegmentedControl value={appearance.theme} options={THEMES} onChange={(v) => void setAppearance("theme", v)} />} />
        <SettingRow
          label="Interface font"
          description="Choose the font for menus, sidebars, panels and conversations. Inter is the default."
          control={<SelectMenu ariaLabel="Interface font" value={appearance.interfaceFont} options={INTERFACE_FONTS} onChange={(v) => void setAppearance("interfaceFont", v)} />}
        />
        {supportsInterfaceZoom() && <ZoomSetting />}
        <SettingRow
          label="Motion"
          description="Reduce animation in streaming responses and other parts of the interface."
          control={<SelectMenu ariaLabel="Motion" value={appearance.motion} options={MOTION} onChange={(v) => void setAppearance("motion", v)} />}
        />
        <SettingRow
          label="Conversation view"
          description="Simple shows each reply without the steps behind it, and one line saying what Coscribe is doing while it works. Detailed shows every step."
          control={<SegmentedControl value={appearance.conversationView} options={CONVERSATION_VIEWS} onChange={(v) => void setAppearance("conversationView", v)} />}
        />
        <SettingRow
          label="Panel layout"
          description="Flexible lets you arrange several panels at once. Tabbed puts them in one side panel so you can switch between them."
          control={<SegmentedControl value={appearance.panelLayout} options={PANEL_LAYOUTS} onChange={(v) => void setAppearance("panelLayout", v)} />}
        />
      </SettingRows>
    </SettingsSection>
  );
}

function ProfileSection({ values, onChange }: Omit<GeneralTabProps, "onStatus">) {
  return (
    <SettingsSection title="Profile">
      <SettingRows>
        <SettingRow
          label="What should Coscribe call you?"
          description="Used in the greeting on the home screen."
          control={
            <input
              aria-label="Your name"
              className={`${fieldClass} w-48`}
              value={values[USER_NAME_KEY] ?? ""}
              placeholder="Your name"
              onChange={(e) => onChange(USER_NAME_KEY, e.target.value)}
            />
          }
        />
      </SettingRows>
    </SettingsSection>
  );
}

export function GeneralTab({ values, onChange, onStatus }: GeneralTabProps) {
  const field = (key: string) => GENERAL_FIELDS.find((f) => f.key === key)!;
  return (
    <div className="flex flex-col gap-10">
      <ProfileSection values={values} onChange={onChange} />

      <AppearanceSection />

      <SettingsSection title="Model">
        <SettingRows>
          <SettingRow
            label={field(DEFAULT_MODEL_KEY).label}
            description={field(DEFAULT_MODEL_KEY).description}
            control={<DefaultModelSelect value={values[DEFAULT_MODEL_KEY] ?? ""} onChange={(v) => onChange(DEFAULT_MODEL_KEY, v)} />}
          />
          <SettingRow
            label="Default mode"
            description="The permission mode a new conversation starts in. Auto lets a reviewer model approve routine work and stop risky actions; Manual asks before every change."
            control={<SegmentedControl value={currentPermissionMode(values[PERMISSION_MODE_KEY])} options={PERMISSION_MODES} onChange={(v) => onChange(PERMISSION_MODE_KEY, v)} />}
          />
          <SettingRow
            label="Allow bypass permissions mode"
            description={
              <>
                Lets conversations and scheduled tasks use Bypass permissions, where Coscribe skips approval prompts.
                That&apos;s risky: it can lead to data loss, damage to your system, or data leaks, for example through
                prompt injection. Hooks and workspace rules can still refuse an action.{" "}
                <a href="https://github.com/OICWS/Coscribe/blob/main/SECURITY.md#what-the-project-does-and-does-not-promise"
                  target="_blank" rel="noreferrer" className="text-[var(--accent)] underline underline-offset-2">
                  See best practices for safe usage
                </a>
              </>
            }
            control={
              <ToggleSwitch
                label="Allow bypass permissions mode"
                on={values[ALLOW_BYPASS_KEY] === "true"}
                onClick={() => onChange(ALLOW_BYPASS_KEY, values[ALLOW_BYPASS_KEY] === "true" ? "false" : "true")}
              />
            }
          />
        </SettingRows>
      </SettingsSection>

      <SessionsTab values={values} onChange={onChange} />

      <SettingsSection title="Instructions">
        <GlobalInstructionsSection active onStatus={onStatus} />
      </SettingsSection>

      <SettingsSection title="Desktop app">
        <SettingRows>
          <SettingRow
            label="Keep running in the background"
            description="Closing the window keeps Coscribe in the tray, so scheduled tasks still run. Turn off to quit when you close it."
            control={
              <ToggleSwitch
                on={values[BACKGROUND_ON_CLOSE_KEY] !== "false"}
                onClick={() => onChange(BACKGROUND_ON_CLOSE_KEY, values[BACKGROUND_ON_CLOSE_KEY] === "false" ? "true" : "false")}
              />
            }
          />
          <SettingRow
            label="Notifications"
            description="When a task run finishes. Problems only: when a run fails or is waiting for you. Clicking one opens the run."
            control={
              <SegmentedControl
                value={NOTIFICATION_LEVELS.find((level) => level.value === values[NOTIFICATIONS_KEY])?.value ?? "all"}
                options={NOTIFICATION_LEVELS}
                onChange={(v) => onChange(NOTIFICATIONS_KEY, v)}
              />
            }
          />
        </SettingRows>
      </SettingsSection>

      <ProxySection />
    </div>
  );
}
