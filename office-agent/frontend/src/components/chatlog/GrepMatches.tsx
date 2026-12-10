import { useContext } from "react";
import { baseName } from "../../lib/fileMentions";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import { matchLabel, matchPlace, type GrepReport } from "./grepReport";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "es"}`;

/** Grep's matches by file: a file's name opens it, and a match's place opens it there (the slide,
 * page or cell; a Word paragraph or a line opens the file). */
export function GrepMatches({ report }: { report: GrepReport }) {
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const open = (path: string, where?: Record<string, unknown>) =>
    view && openMentioned((file) => view(file, where && matchPlace(where)), threadId, path);
  const link = "font-medium text-[var(--accent-ink)] hover:underline";
  return (
    <div className="flex max-h-80 flex-col gap-2 overflow-y-auto px-3 py-2 text-sm">
      {report.files.length === 0 && <p className="text-[var(--muted)]">No matches</p>}
      {report.files.map((file) => (
        <div key={file.path} className="min-w-0">
          <p className="flex min-w-0 items-baseline gap-2">
            <button type="button" className={`truncate ${link}`} title={file.path} onClick={() => open(file.path)}>
              {baseName(file.path)}
            </button>
            {(file.count ?? file.matches.length) > 0 && (
              <span className="shrink-0 text-[var(--muted)]">{plural(file.count ?? file.matches.length, "match")}</span>
            )}
          </p>
          <ul className="mt-0.5 flex flex-col gap-0.5 pl-3">
            {file.matches.map((match, index) => (
              <li key={index} className="min-w-0 [overflow-wrap:anywhere]">
                <button type="button" className={`mr-1.5 ${link}`} onClick={() => open(file.path, match.where)}>
                  {matchLabel(match.where)}
                </button>
                <span className="text-[var(--muted)]">{match.text}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {report.truncated && <p className="text-[var(--muted)]">More matches than shown.</p>}
      {report.notSearched && <p className="text-[var(--muted)]">Not searched: {report.notSearched}</p>}
      {report.skipped > 0 && <p className="text-[var(--muted)]">{report.skipped} files could not be read.</p>}
    </div>
  );
}
