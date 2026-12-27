import { chat } from "../../lib/chatCopy";
import { useContext, useEffect, useState } from "react";
import { SaveNoticeLine } from "../SaveNoticeLine";
import { documentNotice } from "../../lib/saveNotice";
import { filesCopy } from "../../lib/filesCopy";
import { KINDS } from "../../lib/artifacts";
import { baseName, kindName, kindOfFile, madeFiles } from "../../lib/fileMentions";
import { ChevronRightIcon } from "../icons";
import { externalType, sentInResult } from "../../lib/madeOutputs";
import { openThreadFile } from "../../lib/rest";
import { isDocMarkdown, isXlsx } from "../../lib/viewers";
import { FileSheetIcon } from "../files";
import { KindIcon } from "../artifacts";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import { useShownFile } from "./useShownFile";
import type { ToolOrApprovalItem } from "./types";

/** The files a run of calls handed over with SendUserFile, in the order it named them. */
function sentFiles(items: ToolOrApprovalItem[]): string[] {
  const paths = new Set<string>();
  for (const item of items) {
    if (item.toolName === "SendUserFile" && !item.isError) for (const path of sentInResult(item.result)) paths.add(path);
  }
  return [...paths];
}

/** The end of a turn's answer points at what it made: the files the model handed over as the
 * result, or, when it handed none over, the decks and documents its calls made or changed. Each
 * card opens its file in its panel, or in its own program. */
export function FileCards({ items, pending = false, building = [] }: {
  items: ToolOrApprovalItem[];
  pending?: boolean;
  building?: string[];
}) {
  const view = useContext(ViewFile);
  const sent = pending ? [] : sentFiles(items);
  // A rebuild replaces the previous turn's card for that path with one live preview.
  const paths = pending ? building : (sent.length ? sent : madeFiles(items)).filter((path) => !building.includes(path));
  if (!view || paths.length === 0) return null;
  return (
    <div className="mt-2 flex flex-col gap-2" aria-label={sent.length > 0 ? chat("result") : undefined} role={sent.length > 0 ? "group" : undefined}>
      {sent.length > 0 && <p className="text-xs font-medium text-[var(--muted)]">{chat("result")}</p>}
      {paths.map((path) => (
        <FileCard key={path} path={path} view={view} calls={items} sent={sent.length > 0} building={pending} />
      ))}
    </div>
  );
}

/** A sent file keeps its card even where the app has no preview of it (a Markdown file that is no
 * Doc): it is the reply's result, so the card opens it in its own program instead. Every card is
 * the same one button: a file's actions are under its name in its panel, or in the notice above
 * the message box. */
function FileCard({ path, view, calls, sent, building }: {
  path: string;
  view: (path: string) => boolean;
  calls: ToolOrApprovalItem[];
  sent: boolean;
  building: boolean;
}) {
  const threadId = useContext(ThreadIdContext);
  const shown = useShownFile(threadId, path, calls.length);
  // A click before the server has said whether this Markdown file is a Doc waits for its answer.
  const [clicked, setClicked] = useState(false);
  const open = (inApp: boolean) => (inApp ? openMentioned(view, threadId, path) : void openThreadFile(threadId, path, false));
  useEffect(() => {
    if (!clicked || shown === undefined) return;
    setClicked(false);
    open(shown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clicked, shown]);
  if (!shown && !sent && !building) return null;
  const kind = kindOfFile(path);
  const xlsx = isXlsx(path);
  const color = xlsx ? "var(--file-sheet)" : KINDS[kind].colour;
  const name = baseName(path);
  const stem = name.replace(/\.[^.]+$/, "");
  // A Markdown file is a Document only when it is a Doc; any other one is just Markdown.
  const type = xlsx ? "Excel" : isDocMarkdown(path) && !shown ? "Markdown" : externalType(path) ?? kindName(kind);
  return (
    <button
      type="button"
      title={chat("open", { file: name })}
      className="flex w-full max-w-[460px] items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg)] px-3 py-2.5 text-left hover:bg-[var(--card-bg)]"
      onClick={() => (building || shown !== undefined ? open(building || shown === true) : setClicked(true))}
    >
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg" style={{ color, background: `color-mix(in srgb, ${color} 14%, transparent)` }}>
        {xlsx ? <FileSheetIcon className="h-5 w-5" /> : <KindIcon kind={kind} className="h-5 w-5" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{stem}</span>
        <span className="block truncate text-xs text-[var(--muted)]">
          {type} · {building ? chat("building") : name.slice(stem.length)}
        </span>
        {!building && <SaveNoticeLine label={filesCopy("saveLastFile")} notice={documentNotice(calls, path)} />}
      </span>
      <ChevronRightIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
    </button>
  );
}
