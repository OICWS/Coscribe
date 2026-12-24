import { chat } from "../../lib/chatCopy";
import { useContext, useState } from "react";
import { AttachmentDialog } from "../Attachments";
import { attachmentKind } from "../../lib/attachments";
import { baseName } from "../../lib/fileMentions";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import { matchLabel, matchPlace, type GrepReport } from "./grepReport";


/** Grep's matches by file: a file's name opens it, and a match's place opens it there (the slide,
 * page, cell or Word paragraph; a line opens the file). */
export function GrepMatches({ report }: { report: GrepReport }) {
  const partly = report.partlySearched ?? [];
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const [pdf, setPdf] = useState<{ kind: "pdf"; path: string; name: string; page: number } | null>(null);
  const open = (path: string, match?: { where: Record<string, unknown>; text: string }) => {
    const place = match && matchPlace(match.where, match.text);
    if (place?.page !== undefined && attachmentKind(path) === "pdf") {
      setPdf({ kind: "pdf", path, name: baseName(path), page: place.page });
    } else if (view) openMentioned((file) => view(file, place), threadId, path);
  };
  const link = "font-medium text-[var(--accent-ink)] hover:underline";
  return (
    <div className="flex max-h-80 flex-col gap-2 overflow-y-auto px-3 py-2 text-sm">
      {pdf && <AttachmentDialog view={pdf} threadId={threadId} initialPage={pdf.page} onClose={() => setPdf(null)} />}
      {report.files.length === 0 && <p className="text-[var(--muted)]">{chat(partly.length > 0 ? "noMatchesInPart" : "noMatches")}</p>}
      {report.files.map((file) => (
        <div key={file.path} className="min-w-0">
          <p className="flex min-w-0 items-baseline gap-2">
            <button type="button" className={`truncate ${link}`} title={file.path} onClick={() => open(file.path)}>
              {baseName(file.path)}
            </button>
            {(file.count ?? file.matches.length) > 0 && (
              <span className="shrink-0 text-[var(--muted)]">{chat("matches", { count: file.count ?? file.matches.length })}</span>
            )}
          </p>
          <ul className="mt-0.5 flex flex-col gap-0.5 pl-3">
            {file.matches.map((match, index) => (
              <li key={index} className="min-w-0 [overflow-wrap:anywhere]">
                <button type="button" className={`mr-1.5 ${link}`} onClick={() => open(file.path, match)}>
                  {matchLabel(match.where)}
                </button>
                <span className="text-[var(--muted)]">{match.text}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {report.truncated && <p className="text-[var(--muted)]">{chat("moreMatches")}</p>}
      {report.notSearched && <p className="text-[var(--muted)]">{chat("unsearched", { where: report.notSearched })}</p>}
      {partly.length > 0 && <p className="text-[var(--muted)] [overflow-wrap:anywhere]">{chat("partlySearched", { files: partly.map(baseName).join(", ") })}</p>}
      {report.skipped > 0 && <p className="text-[var(--muted)]">{chat("skippedFiles", { count: report.skipped })}</p>}
    </div>
  );
}
