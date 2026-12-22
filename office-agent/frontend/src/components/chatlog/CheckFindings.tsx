import { chat } from "../../lib/chatCopy";
import { useContext } from "react";
import { placeOf, whereLabel, type CheckReport } from "./findingsReport";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";

/** CheckDocument's or ReviewWork's findings, each led by its place: a click opens the file in its
 * panel at that page, slide or cell. What could not be checked is listed first, so it never reads
 * as a pass. */
export function CheckFindings({ report }: { report: CheckReport }) {
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const errors = report.findings.filter((item) => item.severity === "error").length;
  const total = report.findings.length + report.notListed;
  return (
    <div className="flex max-h-80 flex-col gap-1.5 overflow-y-auto px-3 py-2 text-sm">
      {report.summary && <p className="[overflow-wrap:anywhere]">{report.summary}</p>}
      <p className="text-[var(--muted)]">
        {total === 0 ? chat("allClear") : chat(errors ? "toFix" : "findings", { count: total, errors })}
        {report.checked.length > 0 && chat("checked", { names: report.checked.join(chat("listSeparator")) })}
      </p>
      {report.notChecked.map(([name, why]) => (
        <p key={name} className="text-[var(--muted)]">{chat("unchecked", { name, why })}</p>
      ))}
      <ul className="flex flex-col gap-1.5">
        {report.findings.map((item, index) => {
          const place = placeOf(item.where);
          const label = whereLabel(item.where);
          return (
            <li key={index} className="flex gap-2">
              <span
                role="img" aria-label={item.severity === "error" ? chat("error") : chat("warning")}
                className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${item.severity === "error" ? "bg-[var(--danger)]" : "bg-[var(--warning)]"}`}
              />
              <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                {place && view && report.path ? (
                  <button
                    type="button"
                    className="mr-1.5 font-medium text-[var(--accent-ink)] hover:underline"
                    onClick={() => openMentioned((path) => view(path, place), threadId, report.path)}
                  >
                    {label}
                  </button>
                ) : (
                  <span className="mr-1.5 font-medium">{label}</span>
                )}
                {item.problem}
                {item.evidence && <span className="text-[var(--muted)]"> ({item.evidence})</span>}
                {item.fix && <div className="text-[var(--muted)]">{chat("fix", { fix: item.fix })}</div>}
              </div>
            </li>
          );
        })}
      </ul>
      {report.notListed > 0 && <p className="text-[var(--muted)]">{chat("notListed", { count: report.notListed })}</p>}
    </div>
  );
}
