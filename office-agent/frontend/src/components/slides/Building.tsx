import { copy } from "./copy";
import { useContext, useRef, useState } from "react";
import { DraftPages } from "../../lib/draftPages";
import { threadFileUrl } from "../../lib/rest";
import { ExternalLinkIcon } from "../icons";

function DraftFrame({ src, alt }: { src: string; alt: string }) {
  const [decoded, setDecoded] = useState<string>();
  const pending = useRef<HTMLImageElement>(null);
  const visible = decoded ?? src;

  async function show(image: HTMLImageElement) {
    try {
      await image.decode();
    } catch {
      return;
    }
    if (pending.current === image) setDecoded(src);
  }

  // Promote the decoded element itself. Reloading its URL could read a later partial write.
  return (visible === src ? [src] : [visible, src]).map((url) => (
    <img
      key={url}
      ref={url === src ? pending : undefined}
      hidden={url !== visible}
      alt={url === visible ? alt : ""}
      src={url}
      onLoad={(event) => void show(event.currentTarget)}
      className="aspect-video w-full rounded-md border border-[var(--border)] bg-white object-contain"
    />
  ));
}

export function Building({ name, threadId }: { name: string; threadId: string }) {
  const drafts = useContext(DraftPages);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto bg-[var(--stage-bg)] p-4" role="status">
      <p className="text-sm text-[var(--muted)]">
        {copy("building", { name, count: drafts.length })}
      </p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-3">
        {drafts.map((page) => (
          <li key={JSON.stringify([threadId, name, page.path])} className="flex flex-col gap-1">
            <DraftFrame
              alt={page.path.split("/").pop() ?? page.path}
              src={`${threadFileUrl(threadId, page.path)}&v=${page.version}`}
            />
            <span className="truncate text-xs text-[var(--muted)]">{page.path.split("/").pop()}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function NotBuilt({ name, onOpen }: { name: string; onOpen: () => void }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-[var(--stage-bg)] p-6 text-center">
      <p className="max-w-[360px] text-sm text-[var(--muted)]">
        {copy("notBuilt", { name })}
      </p>
      <button
        type="button"
        className="flex h-9 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-sm hover:bg-[var(--card-bg)]"
        onClick={onOpen}
      >
        <ExternalLinkIcon className="h-4 w-4" />
        {copy("openPowerPoint")}
      </button>
    </div>
  );
}
