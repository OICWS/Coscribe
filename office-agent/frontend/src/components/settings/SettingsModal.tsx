import { type ComponentType, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getConfig, updateConfig } from "../../lib/rest";
import type { ConfigResponse } from "../../types/settings";
import { BookOpenIcon, ClockIcon, CloseIcon, BriefcaseIcon, FolderIcon, GlobeIcon, KeyIcon, LockIcon, LinkIcon, SettingsIcon, SparkIcon } from "../icons";
import { ActivityTab } from "./ActivityTab";
import { BrowserTab } from "./BrowserTab";
import { ConnectorsTab } from "./ConnectorsTab";
import { CapabilitiesTab } from "./CapabilitiesTab";
import {
  BACKGROUND_ON_CLOSE_KEY,
  NOTIFICATIONS_KEY,
  CODE_MODEL_KEY,
  CODE_MODULE_ENABLED_KEY,
  GENERAL_FIELDS,
  PERMISSION_MODE_KEY,
  ALLOW_BYPASS_KEY,
  ARCHIVE_INACTIVE_DAYS_KEY,
  BACKGROUND_AGENTS_KEY,
  FLASH_ON_ATTENTION_KEY,
  KEEP_AWAKE_KEY,
  KEEP_AWAKE_ON_BATTERY_KEY,
  PROMPT_SUGGESTIONS_KEY,
  ALLOWED_FOLDERS_CHANGED,
  buildDirEntries,
  changedDirs,
  type DirEntry,
  USER_NAME_KEY,
} from "./fields";
import { DesignSystemsTab } from "./DesignSystemsTab";
import { GeneralTab } from "./GeneralTab";
import { DIALOG_INSET_CLASS, openBackdrops } from "../../lib/titleBar";
import { ProvidersTab } from "./ProvidersTab";
import { SecretsTab } from "./SecretsTab";
import { SettingsSearch } from "./SettingsSearch";
import { useSettingTarget } from "./useSettingTarget";
import { SkillsTab } from "./SkillsTab";
import { WorkspaceTab } from "./WorkspaceTab";

export type SettingsCategory = "general" | "workspace" | "providers" | "skills" | "connectors" | "secrets" | "browser" | "design-systems" | "capabilities" | "activity";

interface CategoryDef {
  id: SettingsCategory;
  label: string;
  icon: ComponentType<{ className?: string }>;
}

// Scheduled Tasks no longer lives here -- moved to the Run mode's own
// "Scheduled" sub-tab (see RunPanel.tsx) as part of the "Nav rail,
// Create/Run split" design pass; Settings is reachable from the nav
// rail's own Settings icon now, not a top-bar gear (see NavRail.tsx).
//
// Grouped like Claude's settings modal: a plain "Settings" group for
// the core config categories, then "Customize" pulled out specifically
// for Skills/Connectors -- the one thing the roadmap explicitly called
// out to align on. The reference's third "Platform" group (an "API
// keys" external link) and its "Plugins" Customize item both have no
// coscribe equivalent yet (no plugin system, no separate platform
// console) -- deliberately not added as empty/placeholder groups or
// nav items; add them for real once there's something behind them.
const GROUPS: { label: string; categories: CategoryDef[] }[] = [
  {
    label: "Settings",
    categories: [
      { id: "general", label: "General", icon: SettingsIcon },
      { id: "workspace", label: "Workspaces", icon: FolderIcon },
      { id: "providers", label: "Providers", icon: KeyIcon },
      { id: "capabilities", label: "Capabilities", icon: BriefcaseIcon },
      { id: "secrets", label: "Secrets", icon: LockIcon },
      { id: "browser", label: "Browser", icon: GlobeIcon },
      { id: "activity", label: "Activity", icon: ClockIcon },
    ],
  },
  {
    label: "Customize",
    categories: [
      { id: "skills", label: "Plugins", icon: BookOpenIcon },
      { id: "connectors", label: "Connectors", icon: LinkIcon },
      { id: "design-systems", label: "Design systems", icon: SparkIcon },
    ],
  },
];

// Every key a tab edits must be here, or Save never sees the change.
const CONFIG_KEYS = [
  ...GENERAL_FIELDS.map((f) => f.key),
  PERMISSION_MODE_KEY,
  ALLOW_BYPASS_KEY,
  BACKGROUND_ON_CLOSE_KEY,
  NOTIFICATIONS_KEY,
  CODE_MODEL_KEY,
  CODE_MODULE_ENABLED_KEY,
  PROMPT_SUGGESTIONS_KEY,
  FLASH_ON_ATTENTION_KEY,
  KEEP_AWAKE_KEY,
  KEEP_AWAKE_ON_BATTERY_KEY,
  BACKGROUND_AGENTS_KEY,
  ARCHIVE_INACTIVE_DAYS_KEY,
  USER_NAME_KEY,
];

interface SettingsModalProps {
  open: boolean;
  initialCategory?: SettingsCategory;
  /** What the first category opens on: for Design systems "new" (its New design system form) or a
   * system's id, for Connectors a connector's name; nothing for the list. */
  start?: string | null;
  /** Starts the conversation that makes a design system from a description (Settings closes first). */
  onDescribeDesignSystem: () => void;
  onCreateSkill: () => void;
  onClose: () => void;
}

/** A workspace saved elsewhere can add Allowed folders; Settings reloads them, or saving its own
 * older copy would take them off again. */
function useAllowedFoldersReload(open: boolean, setConfig: (config: ConfigResponse) => void, setEntries: (entries: DirEntry[]) => void) {
  useEffect(() => {
    if (!open) return;
    const reload = () =>
      void getConfig().then((cfg) => {
        setConfig(cfg);
        setEntries(buildDirEntries(cfg as unknown as Record<string, string | null>));
      });
    window.addEventListener(ALLOWED_FOLDERS_CHANGED, reload);
    return () => window.removeEventListener(ALLOWED_FOLDERS_CHANGED, reload);
  }, [open, setConfig, setEntries]);
}

export function SettingsModal({ open, initialCategory, start, onDescribeDesignSystem, onCreateSkill, onClose }: SettingsModalProps) {
  const [category, setCategory] = useState<SettingsCategory>(initialCategory ?? "general");
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [dirEntries, setDirEntries] = useState<DirEntry[]>([]);
  const [status, setStatus] = useState<{ text: string; error: boolean } | null>(null);

  const { setTarget, content } = useSettingTarget(category);

  useEffect(() => {
    if (!open) return;
    setCategory(initialCategory ?? "general");
    setStatus(null);
    setTarget(initialCategory === "general" && start === "bypass"
      ? { category: "general", label: "Allow bypass permissions mode" }
      : null);
    getConfig().then((cfg) => {
      setConfig(cfg);
      setValues(Object.fromEntries(CONFIG_KEYS.map((key) => [key, (cfg as unknown as Record<string, string | null>)[key] ?? ""])));
      setDirEntries(buildDirEntries(cfg as unknown as Record<string, string | null>));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useAllowedFoldersReload(open, setConfig, setDirEntries);
  const dirty = useMemo(() => {
    const changed: Record<string, string> = {};
    if (!config) return changed;
    for (const key of CONFIG_KEYS) {
      const original = (config as unknown as Record<string, string | null>)[key] ?? "";
      if (values[key] !== original) changed[key] = values[key];
    }
    return { ...changed, ...changedDirs(dirEntries, config as unknown as Record<string, string | null>) };
  }, [config, values, dirEntries]);

  // Saved as you go, once typing pauses, rather than on a button.
  const dirtyKey = JSON.stringify(dirty);
  const unsaved = useRef(dirty);
  unsaved.current = dirty;
  // Closing mustn't drop an edit still waiting out the pause.
  const close = useCallback(() => {
    if (Object.keys(unsaved.current).length > 0) void updateConfig(unsaved.current);
    onClose();
  }, [onClose]);
  useEffect(() => {
    if (!open || Object.keys(dirty).length === 0) return;
    const timer = window.setTimeout(async () => {
      const result = await updateConfig(dirty);
      const rejected = Object.entries(result.rejected);
      if (rejected.length > 0) {
        setStatus({ text: `Not saved -- ${rejected[0][1]}`, error: true });
        return;
      }
      setStatus({ text: result.restart_required ? "Saved. Restart Coscribe to apply." : "Saved", error: false });
      setConfig(await getConfig());
    }, 700);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, dirtyKey]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      // A dialog opened from here (folder picker, a confirmation) takes
      // Escape for itself.
      if (e.key === "Escape" && openBackdrops().length <= 1) close();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, close]);

  useEffect(() => {
    if (status?.text !== "Saved") return;
    const timer = window.setTimeout(() => setStatus(null), 2000);
    return () => window.clearTimeout(timer);
  }, [status]);

  if (!open) return null;

  // Portaled straight to document.body -- real, reproduced bug: rendered
  // in place (a descendant of App's own root, a sibling of BrowserPanel),
  // this modal's `fixed inset-0 z-50` backdrop visually failed to dim
  // BrowserPanel's own content even though z-index math said it should
  // (confirmed the click-blocking half of that *was* correct -- clicks
  // into BrowserPanel were genuinely blocked -- but the paint clearly
  // wasn't matching). A portal to body removes the ambiguity by
  // construction: nothing in App's own tree (BrowserPanel's canvas-based
  // remote-page view included) can end up compositing above a dialog
  // that isn't a descendant of it in the first place.
  return createPortal(
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS} max-sm:px-2 max-sm:pb-2`} onClick={(e) => e.target === e.currentTarget && close()}>
      <div
        className="relative flex h-[min(840px,100%)] w-[min(1100px,100%)] overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] shadow-[var(--shadow)]"
      >
        <button
          type="button"
          aria-label="Close settings"
          className="absolute right-4 top-4 z-10 flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] max-sm:right-2 max-sm:top-2"
          onClick={close}
        >
          <CloseIcon className="h-[18px] w-[18px]" />
        </button>
        <nav className="flex w-[240px] shrink-0 flex-col border-r border-[var(--border)] max-lg:w-[212px] max-sm:w-[164px]">
          <div className="p-4 pb-3 max-sm:p-2">
            <SettingsSearch
              categories={GROUPS.flatMap((g) => g.categories)}
              onPickCategory={setCategory}
              onPickSetting={(id, label) => {
                setCategory(id);
                setTarget({ category: id, label });
              }}
            />
          </div>
          {/* Scrolls on its own, below the search box, so its scrollbar
           * never runs up beside it. */}
          <div className="mb-3 flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-4 pb-2 pt-2 max-sm:px-2">
            {GROUPS.map((group) => (
              <div key={group.label} className="flex flex-col gap-0.5">
                {group.label !== "Settings" && <div className="mb-1 px-3 text-[13px] font-medium text-[var(--muted)]">{group.label}</div>}
                {group.categories.map((cat) => (
                  <button
                    key={cat.id}
                    type="button" data-tour={`settings-${cat.id}`}
                    aria-current={category === cat.id ? "page" : undefined}
                    className={`flex min-h-9 items-center gap-2.5 rounded-lg px-3 py-1.5 text-left text-sm max-sm:gap-1.5 max-sm:px-2 ${
                      category === cat.id ? "bg-[var(--card-bg)] font-medium text-[var(--fg)]" : "text-[var(--fg)]/80 hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
                    }`}
                    onClick={() => setCategory(cat.id)}
                  >
                    <cat.icon className="h-[18px] w-[18px] shrink-0" />
                    {cat.label}
                  </button>
                ))}
              </div>
            ))}
          </div>
        </nav>
        <div className="flex min-w-0 flex-1 flex-col">
          {/* The first heading sits level with the search box (both centred 34px down); the
           * right padding keeps rows clear of the close button as they scroll past it. */}
          <div ref={content} className="@container/settings mb-3 mr-1.5 mt-3 min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable] pl-10 pr-16 pt-[9px] max-lg:pl-5 max-lg:pr-12 max-sm:pl-3 max-sm:pr-10">
            <div className="pb-8">
              {category === "general" && <GeneralTab values={values} onChange={(k, v) => setValues({ ...values, [k]: v })} onStatus={setStatus} />}
              {category === "workspace" && <WorkspaceTab dirEntries={dirEntries} onDirEntriesChange={setDirEntries} />}
              {category === "providers" && <ProvidersTab active={category === "providers"} />}
              {category === "skills" && <SkillsTab active={category === "skills"} onCreateSkill={onCreateSkill} />}
              {category === "connectors" && <ConnectorsTab active={category === "connectors"} start={initialCategory === "connectors" ? start : null} />}
              {category === "design-systems" && (
                <DesignSystemsTab
                  active={category === "design-systems"}
                  start={initialCategory === "design-systems" ? start : null}
                  onDescribe={() => {
                    onClose();
                    onDescribeDesignSystem();
                  }}
                />
              )}
              {category === "secrets" && <SecretsTab active={category === "secrets"} />}
              {category === "browser" && <BrowserTab active={category === "browser"} onOpenWorkspaces={() => setCategory("workspace")} />}
              {category === "capabilities" && <CapabilitiesTab active values={values} onChange={(k, v) => setValues({ ...values, [k]: v })} onOpenEnvironments={() => setCategory("workspace")} onOpenActivity={() => setCategory("activity")} />}
              {category === "activity" && <ActivityTab onNavigate={close} />}
            </div>
          </div>
          {status && (category === "general" || category === "workspace" || category === "capabilities") && (
            <div
              role="status"
              className={`pointer-events-none absolute bottom-4 right-6 rounded-lg border border-[var(--border)] bg-[var(--panel-bg)] px-3 py-1.5 text-sm shadow-[var(--shadow)] ${status.error ? "text-[var(--danger)]" : "text-[var(--muted)]"}`}
            >
              {status.text}
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
