import { panelsCopy } from "../../lib/panelsCopy";
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useDockPanel } from "../dock";
import { ArrowLeftIcon, ArrowRightIcon, CheckIcon, CursorClickIcon, ExternalLinkIcon, MoreIcon, PencilIcon, ReloadIcon } from "../icons";
import { itemClass, menuClass } from "../menuStyle";

interface Action {
  name: string;
  hint?: string;
  icon: typeof ArrowLeftIcon;
  run: () => void;
  disabled?: boolean;
  pressed?: boolean;
}

const button = "flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-35 aria-pressed:bg-[var(--accent-soft)] aria-pressed:text-[var(--accent-ink)]";

function Tool({ action }: { action: Action }) {
  return (
    <button type="button" className={button} title={action.hint ?? action.name} aria-label={action.name}
      aria-pressed={action.pressed} disabled={action.disabled} onClick={action.run}>
      <action.icon className="size-4" />
    </button>
  );
}

function PageActions({ actions }: { actions: Action[] }) {
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<CSSProperties | null>(null);
  const show = () => {
    const box = trigger.current!.getBoundingClientRect();
    const above = box.top - 8;
    const below = window.innerHeight - box.bottom - 8;
    const up = below < 200 && above > below;
    setPlace({
      left: Math.max(8, Math.min(box.right, window.innerWidth - 8) - 216),
      ...(up ? { bottom: window.innerHeight - box.top + 4 } : { top: box.bottom + 4 }),
      maxHeight: up ? above : below,
    });
  };
  const dismiss = () => {
    setPlace(null);
    trigger.current?.focus();
  };
  // The page annotator also handles Escape on window. Its drawing must survive a menu dismissal.
  const escape = useEffectEvent((event: globalThis.KeyboardEvent) => {
    if (place && event.key === "Escape") {
      event.stopImmediatePropagation();
      dismiss();
    }
  });
  useEffect(() => {
    window.addEventListener("keydown", escape, true);
    return () => window.removeEventListener("keydown", escape, true);
  }, []);
  const items = () => Array.from(menu.current?.querySelectorAll<HTMLButtonElement>("button:enabled") ?? []);
  useLayoutEffect(() => {
    if (!place) return;
    (items()[0] ?? menu.current)?.focus();
    const outside = (event: Event) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !trigger.current?.contains(target)) setPlace(null);
    };
    const resize = () => setPlace(null);
    document.addEventListener("mousedown", outside);
    document.addEventListener("focusin", outside);
    window.addEventListener("resize", resize);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("focusin", outside);
      window.removeEventListener("resize", resize);
    };
  }, [place]);
  const navigate = (e: KeyboardEvent) => {
    if (e.key === "Tab") return dismiss();
    const enabled = items();
    if (!enabled.length) return;
    const i = enabled.indexOf(document.activeElement as HTMLButtonElement);
    const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: enabled.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    enabled[(next + enabled.length) % enabled.length].focus();
  };
  const selected = actions.find((a) => a.pressed);
  return (
    <>
      <button ref={trigger} type="button" className={button} aria-label={panelsCopy("tabMorePageActions")} aria-haspopup="menu"
        aria-expanded={!!place} title={selected ? `${panelsCopy("tabMorePageActions")} · ${selected.name}` : panelsCopy("tabMorePageActions")}
        onClick={() => place ? dismiss() : show()} onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); show(); } }}>
        <MoreIcon className={selected ? "size-4 text-[var(--accent-ink)]" : "size-4"} />
      </button>
      {place && createPortal(
        <div ref={menu} role="menu" aria-label={panelsCopy("tabPageActions")} data-native-overlay="" tabIndex={-1} style={place}
          className={`${menuClass} fixed w-[216px] max-w-[calc(100vw-16px)] overflow-y-auto`} onKeyDown={navigate}>
          {actions.map(({ name, icon: Icon, pressed, disabled, run }) => (
            <button key={name} type="button" role={pressed === undefined ? "menuitem" : "menuitemcheckbox"} aria-checked={pressed}
              disabled={disabled} tabIndex={-1} className={`${itemClass} min-h-[35px] focus-visible:bg-[var(--card-bg)] disabled:opacity-40`}
              onClick={() => { dismiss(); run(); }}>
              <Icon className="size-4 shrink-0" />{name}
              {pressed && <CheckIcon className="ml-auto size-4" />}
            </button>
          ))}
        </div>, document.body,
      )}
    </>
  );
}

interface ToolbarProps {
  children: ReactNode;
  back: () => void;
  forward: () => void;
  reload: () => void;
  go?: () => void;
  picking: boolean;
  select: () => void;
  native?: {
    canGoBack: boolean;
    canGoForward: boolean;
    hasPage: boolean;
    external: () => void;
    annotating: boolean;
    annotate: () => void;
  };
}

export function BrowserToolbar({ children, back, forward, reload, go, picking, select, native }: ToolbarProps) {
  const dock = useDockPanel();
  const bar = useRef<HTMLDivElement>(null);
  const [compact, setCompact] = useState(false);
  useLayoutEffect(() => {
    const el = bar.current!;
    const measure = () => { if (el.clientWidth) setCompact(el.clientWidth < 380); };
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    measure();
    return () => observer.disconnect();
  }, []);
  const disabled = native && !native.hasPage;
  const history: Action[] = [
    { name: panelsCopy("forward"), icon: ArrowRightIcon, run: forward, disabled: native && !native.canGoForward },
    { name: panelsCopy("reload"), icon: ReloadIcon, run: reload, disabled },
  ];
  const external = native && { name: panelsCopy("external"), icon: ExternalLinkIcon, run: native.external, disabled };
  const tools: Action[] = [];
  if (native) tools.push({ name: panelsCopy("annotate"), hint: panelsCopy("annotateHint"), icon: PencilIcon, run: native.annotate, pressed: native.annotating, disabled });
  tools.push({ name: panelsCopy("element"), hint: panelsCopy("selectHint"), icon: CursorClickIcon, run: select, pressed: picking, disabled });
  return (
    <div ref={bar} role="group" aria-label={panelsCopy("tabBrowserNavigation")}
      className={`flex shrink-0 items-center gap-0.5 border-b border-[var(--border)] px-1.5 ${native ? "pb-1.5" : "py-1.5"}`}>
      <Tool action={{ name: panelsCopy("back"), icon: ArrowLeftIcon, run: back, disabled: native && !native.canGoBack }} />
      {!compact && history.map((action) => <Tool key={action.name} action={action} />)}
      <div className="mx-0.5 flex h-8 min-w-0 flex-1 items-center rounded-lg border border-[var(--border)] bg-[var(--field-bg)] focus-within:border-[var(--accent)]">
        {children}
        {go && <button type="button" className={`${button} mr-0.5 text-xs font-medium`} onClick={go}>{panelsCopy("go")}</button>}
        {!compact && external && <Tool action={external} />}
      </div>
      {compact
        ? !dock.hidden && <PageActions key={dock.boundsKey} actions={[...history, ...(external ? [external] : []), ...tools]} />
        : tools.map((action) => <Tool key={action.name} action={action} />)}
    </div>
  );
}
