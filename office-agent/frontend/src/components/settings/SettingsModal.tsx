import { useAppearance } from "../../lib/appearance";
import { t, type MessageKey } from "../../lib/i18n";
import { type ComponentType, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getConfig, updateConfig } from "../../lib/rest";
import type { ConfigResponse } from "../../types/settings";
import { ArchiveIcon, ClockIcon, CloseIcon, BriefcaseIcon, FolderIcon, GlobeIcon, KeyIcon, LockIcon, LinkIcon, SettingsIcon, SparkIcon } from "../icons";
import { ActivityTab } from "./ActivityTab";
import { BrowserTab } from "./BrowserTab";
import { CapabilitiesTab } from "./CapabilitiesTab";
import {
  BACKGROUND_ON_CLOSE_KEY,
  NOTIFICATIONS_KEY,
  CODE_MODEL_KEY,
  CODE_MODULE_ENABLED_KEY,
  DEFAULT_MODEL_KEY,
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
import { StorageTab } from "./storage/StorageTab";
import { useSettingTarget } from "./useSettingTarget";
import { PluginsTab } from "./PluginsTab";
import { WorkspaceTab } from "./WorkspaceTab";

export type SettingsCategory = "general" | "workspace" | "providers" | "plugins" | "skills" | "connectors" | "secrets" | "browser" | "design-systems" | "capabilities" | "activity" | "storage";

interface CategoryDef {
  id: SettingsCategory;
  label: MessageKey;
  keywords?: MessageKey;
  icon: ComponentType<{ className?: string }>;
}

const GROUPS: { label: MessageKey; categories: CategoryDef[] }[] = [
  {
    label: "settings",
    categories: [
      { id: "general", label: "general", keywords: "generalKeywords", icon: SettingsIcon },
      { id: "workspace", label: "workspaces", icon: FolderIcon },
      { id: "providers", label: "providers", keywords: "providersKeywords", icon: KeyIcon },
      { id: "capabilities", label: "capabilities", icon: BriefcaseIcon },
      { id: "secrets", label: "secrets", keywords: "secretsKeywords", icon: LockIcon },
      { id: "browser", label: "browser", icon: GlobeIcon },
      { id: "activity", label: "activity", icon: ClockIcon },
      { id: "storage", label: "storage", keywords: "storageKeywords", icon: ArchiveIcon },
    ],
  },
  {
    label: "customize",
    categories: [
      { id: "plugins", label: "pluginsTab", keywords: "pluginsTabKeywords", icon: LinkIcon },
      { id: "design-systems", label: "designSystems", keywords: "designKeywords", icon: SparkIcon },
    ],
  },
];

function CategoryButton({ cat, selected, onPick }: {
  cat: CategoryDef;
  selected: boolean;
  onPick: (category: SettingsCategory) => void;
}) {
  return (
    <button
      type="button" data-tour={`settings-${cat.id}`}
      aria-current={selected ? "page" : undefined}
      aria-label={t(cat.label)} title={t(cat.label)}
      className={`flex min-h-9 items-center gap-3 rounded-lg px-3 text-left text-[15px] [&:lang(zh)]:text-base ${
        selected ? "bg-[var(--card-bg)] font-medium text-[var(--fg)]" : "text-[var(--fg)]/80 hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      }`}
      onClick={() => onPick(cat.id)}
    >
      <cat.icon className="h-[18px] w-[18px] shrink-0" />
      <span className="min-w-0 max-sm:sr-only">{t(cat.label)}</span>
    </button>
  );
}

function SettingsNavigation({ category, setCategory, openSetting }: {
  category: SettingsCategory;
  setCategory: (category: SettingsCategory) => void;
  openSetting: (id: SettingsCategory, label?: string) => void;
}) {
  return (
    <nav className="flex w-[76px] sm:w-[164px] md:w-[240px] shrink-0 flex-col border-r border-[var(--border)]">
      <div className="p-4 pb-3 max-sm:focus-within:relative max-sm:focus-within:z-20 max-sm:focus-within:w-[min(260px,80vw)]">
        <SettingsSearch
          categories={GROUPS.flatMap((g) => g.categories)}
          onPickCategory={setCategory}
          onPickSetting={openSetting}
        />
      </div>
      {/* Scrolls on its own, below the search box, so its scrollbar
       * never runs up beside it. */}
      <div className="mb-3 flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-4 pb-2 pt-2">
        {GROUPS.map((group) => (
          <div key={group.label} className="flex flex-col gap-0.5">
            {group.label !== "settings" && <div className="mb-1 px-3 text-[13px] text-[var(--muted)] max-sm:sr-only">{t(group.label)}</div>}
            {group.categories.map((cat) => (
              <CategoryButton
                key={cat.id} cat={cat} selected={category === cat.id || (cat.id === "plugins" && (category === "skills" || category === "connectors"))}
                onPick={setCategory}
              />
            ))}
          </div>
        ))}
      </div>
    </nav>
  );
}

// Every key a tab edits must be here, or Save never sees the change.
const CONFIG_KEYS = [
  DEFAULT_MODEL_KEY,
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

export type SaveStatus = { text: MessageKey; reason?: string; error: boolean };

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
  const chinese = useAppearance().uiLanguage === "zh-CN";
  const [category, setCategory] = useState<SettingsCategory>(initialCategory ?? "general");
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [dirEntries, setDirEntries] = useState<DirEntry[]>([]);
  const [status, setStatus] = useState<SaveStatus | null>(null);

  const { setTarget, content } = useSettingTarget(category);
  const openSetting = (id: SettingsCategory, label?: string) => {
    setCategory(id);
    setTarget(label ? { category: id, label } : null);
  };

  useEffect(() => {
    if (!open) return;
    setCategory(initialCategory ?? "general");
    setStatus(null);
    setTarget(initialCategory === "general" && start === "bypass"
      ? { category: "general", label: t("bypass") }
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
      const result = await updateConfig(dirty).catch(() => null);
      if (!result) {
        setStatus({ text: "saveInterrupted", error: true });
        return;
      }
      const rejected = Object.entries(result.rejected);
      if (rejected.length > 0) {
        setStatus({ text: "saveError", reason: rejected[0][1], error: true });
        return;
      }
      setStatus({ text: result.restart_required ? "savedRestart" : "saved", error: false });
      void getConfig().then(setConfig, () => setStatus({ text: "saveInterrupted", error: true }));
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
    if (status?.text !== "saved") return;
    const timer = window.setTimeout(() => setStatus(null), 2000);
    return () => window.clearTimeout(timer);
  }, [status]);

  if (!open) return null;
  const plugins = category === "plugins" || category === "skills" || category === "connectors";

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
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`} onClick={(e) => e.target === e.currentTarget && close()}>
      <div
        className="relative flex h-[min(840px,100%)] w-[min(1100px,100%)] overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] shadow-[var(--shadow)]
          has-[[data-plugin-settings]]:w-[min(1260px,100%)] has-[[data-plugin-settings]]:pt-[54px] has-[[data-plugin-settings]]:[&>header]:flex
          has-[[data-plugin-market]]:w-[min(1344px,100%)] has-[[data-plugin-market]]:[&>nav]:hidden
          has-[[data-plugin-market],[data-plugin-settings]]:h-[min(1000px,100%)]"
      >
        {plugins && (
          <header className="absolute inset-x-0 top-0 hidden h-[54px] items-center border-b border-[var(--border)] px-5 text-lg font-semibold">
            {t("settings")}
          </header>
        )}
        <button
          type="button"
          aria-label={t("closeSettings")}
          className="absolute right-4 top-4 z-10 flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
          onClick={close}
        >
          <CloseIcon className="h-[18px] w-[18px]" />
        </button>
        <SettingsNavigation category={category} setCategory={setCategory} openSetting={openSetting} />
        <div className="flex min-w-0 flex-1 flex-col">
          {/* The first heading sits level with the search box (both centred 34px down); the
           * right padding keeps rows clear of the close button as they scroll past it. */}
          <div ref={content} data-settings-scroll="" className="mb-3 mr-1.5 mt-3 min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable] pl-3 pr-3 pt-12 md:pl-10 md:pr-16 md:pt-[9px]
            has-[[data-plugin-settings]]:pt-1 has-[[data-plugin-settings]]:md:px-6 has-[[data-plugin-settings]]:md:pt-2
            has-[[data-plugin-market]]:md:px-16 has-[[data-plugin-market]]:md:pt-7">
            <div className="pb-8">
              {category === "general" && <GeneralTab values={values} onChange={(k, v) => setValues({ ...values, [k]: v })} onStatus={setStatus} />}
              {category === "workspace" && <WorkspaceTab dirEntries={dirEntries} onDirEntriesChange={setDirEntries} />}
              {category === "providers" && <ProvidersTab active={category === "providers"} />}
              {plugins && (
                <PluginsTab
                  key={category}
                  initialFilter={category === "plugins" ? "all" : category}
                  start={initialCategory === "connectors" && category === "connectors" ? start ?? null : null}
                  onCreateSkill={onCreateSkill}
                  onOpenBrowser={() => setCategory("browser")}
                  onOpenWorkspaces={() => setCategory("workspace")}
                />
              )}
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
              {category === "storage" && <StorageTab onNavigate={close} onOpenSetting={openSetting} />}
            </div>
          </div>
          {status && (category === "general" || category === "workspace" || category === "capabilities") && (
            <div
              role="status"
              className={`pointer-events-none absolute bottom-4 right-6 rounded-lg border border-[var(--border)] bg-[var(--panel-bg)] px-3 py-1.5 text-sm shadow-[var(--shadow)] ${status.error ? "text-[var(--danger)]" : "text-[var(--muted)]"}`}
            >
              {t(status.text, { reason: chinese ? t("recheckSettings") : status.reason ?? "" })}
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
