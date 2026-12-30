import { readStored, writeStored } from "../lib/storage";
import { chat } from "../lib/chatCopy";
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { rememberModel, splitChoices, type ModelChoice } from "../lib/pickerModels";
import { getProviders } from "../lib/rest";
import { useClickOutside } from "../lib/useClickOutside";
import { CheckIcon, ChevronDownIcon, ChevronRightIcon, SparkIcon } from "./icons";
import { ModelTip, type ModelTipAnchor } from "./ModelTip";

interface ModelPickerProps {
  currentModel: string;
  onSwitch: (model: string) => void;
}

const RECENT_KEY = "coscribe.recentModels";

function loadRecent(): string[] {
  try {
    const stored: unknown = JSON.parse(readStored(RECENT_KEY) ?? "[]");
    return Array.isArray(stored) ? stored.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

function saveRecent(recent: string[]) {
  try {
    writeStored(RECENT_KEY, JSON.stringify(recent));
  } catch {
    // Without storage the menu falls back to the configured order.
  }
}

function choicesOf(providers: Awaited<ReturnType<typeof getProviders>>): ModelChoice[] {
  return Object.entries(providers).flatMap(([provider, info]) =>
    info.models.filter((row) => row.kind === "chat").map((row) => ({ provider, title: info.title, value: `${provider}:${row.id}`, row })),
  );
}

export function ModelPicker({ currentModel, onSwitch }: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [choices, setChoices] = useState<ModelChoice[]>([]);
  const [recent, setRecent] = useState<string[]>(loadRecent);
  const [tip, setTip] = useState<ModelTipAnchor | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const close = () => {
    setOpen(false);
    setMoreOpen(false);
    setTip(null);
  };
  useClickOutside(rootRef, close, open);

  useEffect(() => {
    if (!open) return;
    // Re-fetched on every pill open, not cached -- a provider added
    // moments ago in Settings should show up here without a page reload.
    getProviders()
      .then((providers) => setChoices(choicesOf(providers)))
      .catch(() => {});
  }, [open]);

  const { top, more } = splitChoices(choices, currentModel, recent);

  const pick = (value: string) => {
    close();
    const next = rememberModel(recent, value);
    setRecent(next);
    saveRecent(next);
    if (value !== currentModel) onSwitch(value);
  };

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { close(); return; }
      const tag = (event.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      const choice = top[Number(event.key) - 1];
      if (event.key < "1" || event.key > "9" || !choice) return;
      event.preventDefault();
      pick(choice.value);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  });

  const shortLabel = currentModel.includes(":") ? currentModel.split(":", 2)[1] : currentModel || chat("selectModel");
  const row = (choice: ModelChoice, shortcut: number | null, side: "left" | "right" = "right") => (
    <ModelOption
      key={choice.value}
      choice={choice}
      active={choice.value === currentModel}
      shortcut={shortcut}
      onPick={() => pick(choice.value)}
      onHover={(e) => setTip({ anchor: e.currentTarget, row: choice.row, provider: choice.title, side })}
      onLeave={() => setTip(null)}
    />
  );

  return (
    <div data-tour="model" className="min-w-8 max-w-[9rem]" ref={rootRef}>
      <button
        type="button"
        data-testid="model-pill"
        aria-haspopup="menu" aria-expanded={open} title={shortLabel}
        className="flex h-8 max-w-full items-center gap-1 rounded-lg px-2 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => (open ? close() : setOpen(true))}
      >
        <SparkIcon aria-hidden="true" className="size-4 @[275px]:hidden" />
        <span className="truncate @max-[275px]:sr-only">{shortLabel}</span>
        <ChevronDownIcon className="h-3.5 w-3.5 shrink-0 @max-[320px]:hidden" />
      </button>
      {open && (
        <div
          role="menu" data-native-overlay=""
          className="absolute bottom-full right-0 z-20 mb-1 w-64 max-w-full @max-[540px]:max-h-[60dvh] @max-[540px]:overflow-y-auto rounded-[12px] border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]"
        >
          {top.map((choice, index) => row(choice, index + 1))}
          {choices.length === 0 && <div className="px-3 py-2 text-sm text-[var(--muted)]">{chat("noModels")}</div>}
          {more.length > 0 && (
            <MoreModels open={moreOpen} onOpen={setMoreOpen}>
              {more.map((choice) => row(choice, null, "left"))}
            </MoreModels>
          )}
        </div>
      )}
      <ModelTip tip={open ? tip : null} />
    </div>
  );
}

/** Keep all models in one scrollable list when a submenu would leave the conversation. */
function MoreModels({ open, onOpen, children }: { open: boolean; onOpen: (open: boolean) => void; children: ReactNode }) {
  return (
    <div className="relative mt-1 border-t border-[var(--border)] pt-1" onMouseLeave={() => onOpen(false)}>
      <button
        type="button"
        aria-expanded={open}
        className={`hidden @[540px]:flex w-full items-center justify-between rounded-lg px-3 py-2 text-sm hover:bg-[var(--card-bg)] ${open ? "bg-[var(--card-bg)]" : ""}`}
        onMouseEnter={() => onOpen(true)}
        onClick={() => onOpen(!open)}
      >
        {chat("moreModels")}
        <ChevronRightIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
      </button>
      <div className={`@[540px]:absolute @[540px]:bottom-0 @[540px]:right-full @[540px]:w-64 @[540px]:pr-1 ${open ? "" : "@[540px]:hidden"}`}>
        <div className="@[540px]:max-h-80 @[540px]:overflow-y-auto @[540px]:rounded-[12px] @[540px]:border border-[var(--border)] bg-[var(--panel-bg)] @[540px]:p-1 @[540px]:shadow-[var(--shadow)]">
          {children}
        </div>
      </div>
    </div>
  );
}

function ModelOption({
  choice,
  active,
  shortcut,
  onPick,
  onHover,
  onLeave,
}: {
  choice: ModelChoice;
  active: boolean;
  shortcut: number | null;
  onPick: () => void;
  onHover: (e: MouseEvent<HTMLButtonElement>) => void;
  onLeave: () => void;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[var(--card-bg)]"
      onClick={onPick}
      onMouseEnter={onHover}
      onMouseLeave={onLeave}
    >
      <span className="truncate">{choice.row.name}</span>
      {active ? (
        <CheckIcon className="h-4 w-4 shrink-0 text-[var(--accent)]" />
      ) : (
        shortcut !== null && <span className="text-xs text-[var(--muted)]">{shortcut}</span>
      )}
    </button>
  );
}
