import { copy } from "./copy";
import { useContext } from "react";
import { DraftPages } from "../../lib/draftPages";
import { threadFileUrl } from "../../lib/rest";
import { ExternalLinkIcon } from "../icons";

export function Building({ name, threadId }: { name: string; threadId: string }) {
  const drafts = useContext(DraftPages);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto bg-[var(--stage-bg)] p-4" role="status">
      <p className="text-sm text-[var(--muted)]">
        {copy("building", { name, count: drafts.length })}
      </p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-3">
        {drafts.map((page) => (
          <li key={page.path} className="flex flex-col gap-1">
            <img
              alt={page.path.split("/").pop()}
              src={`${threadFileUrl(threadId, page.path)}&v=${page.version}`}
              className="aspect-video w-full rounded-md border border-[var(--border)] bg-white object-contain"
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
