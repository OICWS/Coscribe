import { panelsCopy } from "../../lib/panelsCopy";
import type { BrowserCapture } from "../../lib/browserCapture";

export type { BrowserCapture };

export interface PickedElement {
  screenshot: string; // base64 jpeg, no data: prefix yet
  text: string;
  tag: string;
}

export function PickedPreview({
  picked,
  onDiscard,
  onSendToChat,
}: {
  picked: PickedElement;
  onDiscard: () => void;
  onSendToChat: (capture: BrowserCapture) => void;
}) {
  return (
    <div className="flex flex-col gap-2 border-t border-[var(--border)] p-2.5">
      <img
        src={`data:image/jpeg;base64,${picked.screenshot}`}
        alt={panelsCopy("selected")}
        className="max-h-32 w-full rounded-md border border-[var(--border)] object-contain"
      />
      {picked.text && <p className="truncate text-xs text-[var(--muted)]">{picked.text}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className="rounded-md border border-[var(--border)] px-3 py-1 text-xs" onClick={onDiscard}>
          {panelsCopy("discard")}
        </button>
        <button
          type="button"
          className="rounded-md bg-[var(--primary)] px-3 py-1 text-xs font-medium text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"
          onClick={() => {
            onSendToChat({
              name: `${picked.tag || "element"}.jpg`,
              dataUrl: `data:image/jpeg;base64,${picked.screenshot}`,
              text: picked.text || undefined,
              tag: picked.tag || undefined,
            });
            onDiscard();
          }}
        >
          {panelsCopy("add")}
        </button>
      </div>
    </div>
  );
}
