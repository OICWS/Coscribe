import { chat } from "../../lib/chatCopy";
import { useContext } from "react";
import { changeLabel, changePlace, type CompareReport } from "./compareReport";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";

const MARK = { added: "mark_added", removed: "mark_removed", changed: "mark_changed" } as const;

/** CompareDocuments' changes, each led by its place: a click opens the file at that slide or cell,
 * the earlier file for a removed one. */
export function CompareChanges({ report }: { report: CompareReport }) {
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const counts = [
    report.changed && chat("count_changed", { count: report.changed }),
    report.added && chat("count_added", { count: report.added }),
    report.removed && chat("count_removed", { count: report.removed }),
  ].filter(Boolean);
  return (
    <div className="flex max-h-80 flex-col gap-1.5 overflow-y-auto px-3 py-2 text-sm">
      <p className="text-[var(--muted)]">{counts.length ? counts.join(chat("listSeparator")) : chat("same")}</p>
      <ul className="flex flex-col gap-1.5">
        {report.changes.map((item, index) => {
          const target = changePlace(report, item);
          const label = changeLabel(item.where);
          return (
            <li key={index} className="min-w-0 [overflow-wrap:anywhere]">
              {target && view ? (
                <button
                  type="button"
                  className="mr-1.5 font-medium text-[var(--accent-ink)] hover:underline"
                  onClick={() => openMentioned((path) => view(path, target.place), threadId, target.path)}
                >
                  {label}
                </button>
              ) : (
                <span className="mr-1.5 font-medium">{label}</span>
              )}
              <span className="text-[var(--muted)]">{chat(MARK[item.change])}</span>
              {item.before && (
                <p className={`whitespace-pre-wrap text-[var(--muted)] ${item.after ? "line-through" : ""}`}>{item.before}</p>
              )}
              {item.after && <p className="whitespace-pre-wrap">{item.after}</p>}
            </li>
          );
        })}
      </ul>
      {report.notListed > 0 && <p className="text-[var(--muted)]">{chat("notListed", { count: report.notListed })}</p>}
    </div>
  );
}
