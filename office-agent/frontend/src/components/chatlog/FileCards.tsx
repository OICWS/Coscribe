import { useContext, useState } from "react";
import { KINDS } from "../../lib/artifacts";
import { baseName, KIND_WORDS, kindOfFile, madeFiles } from "../../lib/fileMentions";
import { ChevronRightIcon, MoreIcon } from "../icons";
import { externalType } from "../../lib/madeOutputs";
import { openThreadFile } from "../../lib/rest";
import { isDocx, isXlsx } from "../../lib/viewers";
import { FileSheetIcon } from "../files";
import { KindIcon, PanelFileMenu } from "../artifacts";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import { useShownFile } from "./useShownFile";
import type { ToolOrApprovalItem } from "./types";

/** The files a run of calls handed over with SendUserFile, in the order it named them. */
function sentFiles(items: ToolOrApprovalItem[]): string[] {
  const paths = new Set<string>();
  for (const item of items) {
    if (item.toolName !== "SendUserFile" || item.isError) continue;
    let result = item.result;
    try {
      if (typeof result === "string") result = JSON.parse(result);
    } catch {
      continue;
    }
    const sent = (result as { sent?: unknown } | null | undefined)?.sent;
    if (!Array.isArray(sent)) continue;
    for (const file of sent) if (typeof (file as { path?: unknown })?.path === "string") paths.add((file as { path: string }).path);
  }
  return [...paths];
}

/** The end of a turn's answer points at what it made: the files the model handed over as the
 * result, or, when it handed none over, the decks and documents its calls made or changed. Each
 * card opens its file in its panel, or in its own program. */
export function FileCards({ items }: { items: ToolOrApprovalItem[] }) {
  const view = useContext(ViewFile);
  const sent = sentFiles(items);
  const paths = sent.length > 0 ? sent : madeFiles(items);
  if (!view || paths.length === 0) return null;
  return (
    <div className="mt-2 flex flex-col gap-2" aria-label={sent.length > 0 ? "Result" : undefined} role={sent.length > 0 ? "group" : undefined}>
      {sent.length > 0 && <p className="text-xs font-medium text-[var(--muted)]">Result</p>}
      {paths.map((path) => (
        <FileCard key={path} path={path} view={view} calls={items.length} sent={sent.length > 0} />
      ))}
    </div>
  );
}

/** A sent file keeps its card even where the app has no preview of it (a Markdown file that is no
 * Doc): it is the reply's result, so the card opens it in its own program instead. */
function FileCard({ path, view, calls, sent }: { path: string; view: (path: string) => boolean; calls: number; sent: boolean }) {
  const threadId = useContext(ThreadIdContext);
  const [menu, setMenu] = useState<DOMRect | null>(null);
  const shown = useShownFile(threadId, path, calls);
  if (!shown && !sent) return null;
  const kind = kindOfFile(path);
  const xlsx = isXlsx(path);
  const officePreview = xlsx || isDocx(path);
  const color = xlsx ? "var(--file-sheet)" : KINDS[kind].colour;
  const name = baseName(path);
  const stem = name.replace(/\.[^.]+$/, "");
  return (
    <div className="flex w-full max-w-[460px] items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] pr-2">
      <button
        type="button"
        title={`Open ${name}`}
        className="flex min-w-0 flex-1 items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-[var(--card-bg)]"
        onClick={() => (shown ? openMentioned(view, threadId, path) : void openThreadFile(threadId, path, false))}
      >
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg" style={{ color, background: `color-mix(in srgb, ${color} 14%, transparent)` }}>
          {xlsx ? <FileSheetIcon className="h-5 w-5" /> : <KindIcon kind={kind} className="h-5 w-5" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{stem}</span>
          <span className="block truncate text-xs text-[var(--muted)]">
            {xlsx ? "Excel" : externalType(path) ?? KIND_WORDS[kind]} · {name.slice(stem.length)}
          </span>
        </span>
        <ChevronRightIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
      </button>
      {(officePreview || sent) && <button type="button" aria-label={`File options for ${name}`} aria-haspopup="menu"
        aria-expanded={!!menu} className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)]"
        onClick={(event) => setMenu(event.currentTarget.getBoundingClientRect())}>
        <MoreIcon className="h-4 w-4" />
      </button>}
      {menu && <PanelFileMenu anchor={menu} threadId={threadId} path={path} onClose={() => setMenu(null)} />}
    </div>
  );
}
