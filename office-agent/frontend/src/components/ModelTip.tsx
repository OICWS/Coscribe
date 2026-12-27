import { useLayoutEffect, useRef, type ComponentType, type SVGProps } from "react";
import { chat } from "../lib/chatCopy";
import { createPortal } from "react-dom";
import { inputCards, modelFacts, outputCards, providerCards } from "../lib/modelMarks";
import type { ModelRow } from "../types/settings";
import { EyeIcon, FileTextIcon, GlobeIcon } from "./icons";
import { ImageIcon, MicIcon, VideoIcon } from "./modelIcons";

export interface ModelTipAnchor {
  anchor: Element;
  row: ModelRow;
  /** The provider's title, shown after the model's name. */
  provider: string;
  /** Where it goes when there is room: a submenu opening to the left keeps its tips there too. */
  side?: "left" | "right";
}

const WIDTH = 300;
const GAP = 8;

function Cards({ title, labels }: { title: string; labels: string[] }) {
  if (labels.length === 0) return null;
  const CARD_ICONS: Record<string, ComponentType<SVGProps<SVGSVGElement>>> = {
    [chat("vision")]: EyeIcon,
    PDF: FileTextIcon,
    [chat("audio")]: MicIcon,
    [chat("video")]: VideoIcon,
    [chat("image")]: ImageIcon,
    [chat("webSearch")]: GlobeIcon,
  };
  return (
    <div className="flex flex-col gap-1.5">
      <div className="text-[11px] opacity-60">{title}</div>
      <div className="flex flex-wrap gap-1.5">
        {labels.map((label) => {
          const Icon = CARD_ICONS[label];
          return (
            <span key={label} className="flex items-center gap-1.5 rounded-md bg-[color-mix(in_srgb,var(--bg)_16%,transparent)] px-2 py-1 text-xs">
              {Icon && <Icon className="h-3.5 w-3.5" />}
              {label}
            </span>
          );
        })}
      </div>
    </div>
  );
}

function placeTip(tip: ModelTipAnchor, card: HTMLDivElement) {
  const rect = tip.anchor.getBoundingClientRect();
  const { clientWidth: viewportWidth, clientHeight: viewportHeight } = document.documentElement;
  const width = Math.min(WIDTH, Math.max(1, viewportWidth - 2 * GAP));
  card.style.width = `${width}px`;
  // Measure after constraining the width, since the capability rows can wrap.
  const height = card.getBoundingClientRect().height;
  const roomRight = rect.right + GAP + width <= viewportWidth - GAP;
  const roomLeft = rect.left - GAP - width >= GAP;
  const onLeft = tip.side === "left" ? roomLeft || !roomRight : !roomRight;
  const left = onLeft ? rect.left - GAP - width : rect.right + GAP;
  const top = rect.top + (rect.height - height) / 2;
  card.style.left = `${Math.max(GAP, Math.min(left, viewportWidth - GAP - width))}px`;
  card.style.top = `${Math.max(GAP, Math.min(top, viewportHeight - GAP - height))}px`;
}

/** Portaled so the menu cannot clip the tip; keep it within the viewport when it fits. */
export function ModelTip({ tip }: { tip: ModelTipAnchor | null }) {
  const card = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = card.current;
    if (!tip || !element) return;
    const place = () => placeTip(tip, element);
    place();
    const observer = new ResizeObserver(place);
    observer.observe(element);
    observer.observe(tip.anchor);
    window.addEventListener("resize", place);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [tip]);
  if (!tip) return null;
  const { row, provider } = tip;
  return createPortal(
    <div
      ref={card}
      role="tooltip"
      className="pointer-events-none fixed z-[1000] flex flex-col gap-3 rounded-xl bg-[var(--fg)] px-3.5 py-3 text-[13px] leading-snug text-[var(--bg)] shadow-[var(--shadow)]"
    >
      <div>
        <span className="font-medium">{row.name}</span>
        <span className="opacity-60"> · {provider}</span>
      </div>
      {row.known ? (
        <>
          <Cards title={chat("input")} labels={inputCards(row)} />
          <Cards title={chat("outputKinds")} labels={outputCards(row)} />
          {modelFacts(row).length > 0 && (
            <div className="flex flex-col gap-0.5 opacity-80">
              {modelFacts(row).map((fact) => (
                <div key={fact}>{fact}</div>
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="opacity-80">{chat("unknownModel")}</div>
      )}
      <Cards title={chat("viaProvider")} labels={providerCards(row)} />
    </div>,
    document.body,
  );
}
