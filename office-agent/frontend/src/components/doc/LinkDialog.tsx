import { copy } from "./copy";
import type { Editor } from "@tiptap/core";
import { useState } from "react";
import { createPortal } from "react-dom";
import { DIALOG_INSET_CLASS } from "../../lib/titleBar";

const LINK_START = /^(https?:\/\/|mailto:)/i;
const LOCAL_START = /^(#|\.{0,2}\/)/;
const ending = (address: string) => /\.[a-z0-9]+$/i.exec(address.replace(/[?#].*$/, ""))?.[0].toLowerCase();

/** The address a link gets for what was typed. A bare name is a web site, unless the link already
 * points to a file beside the document and the new name is a file of that kind too. */
export function linkAddress(typed: string, before: string): string {
  const beside = before && !LINK_START.test(before) && ending(typed) !== undefined && ending(typed) === ending(before);
  return LINK_START.test(typed) || LOCAL_START.test(typed) || typed === before || beside ? typed : `https://${typed}`;
}

/** The address of the selected words' link, asked in the app's own dialog. */
export function LinkDialog({ editor, onClose }: { editor: Editor; onClose: () => void }) {
  const [before] = useState<string>((editor.getAttributes("link").href as string | undefined) ?? "");
  const [address, setAddress] = useState(before);
  const apply = () => {
    const wanted = address.trim();
    if (wanted === before) editor.commands.focus();
    else if (!wanted) editor.chain().focus().extendMarkRange("link").unsetLink().run();
    else editor.chain().focus().extendMarkRange("link").setLink({ href: linkAddress(wanted, before) }).run();
    onClose();
  };
  return createPortal(
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`} onClick={onClose}>
      <form
        className="w-[min(420px,100vw-2rem)] rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-4 shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          apply();
        }}
      >
        <div className="mb-3 text-sm font-medium">{copy("link")}</div>
        <input
          autoFocus
          aria-label={copy("address")}
          placeholder="https://"
          value={address}
          className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--field-bg)] px-3 text-sm outline-none focus:border-[var(--focus)]"
          onChange={(e) => setAddress(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && onClose()}
        />
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className="rounded-md border border-[var(--border)] px-3 py-1.5 text-sm hover:bg-[var(--card-bg)]" onClick={onClose}>
            {copy("cancel")}
          </button>
          <button type="submit" className="rounded-md bg-[var(--primary)] px-3 py-1.5 text-sm text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]">
            {address.trim() ? copy("apply") : copy("removeLink")}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
