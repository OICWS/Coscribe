import { filesCopy } from "../lib/filesCopy";
import { useViewerContent } from "../lib/useOpenFile";
import { useEffect, useState } from "react";
import { SpreadsheetGrid } from "./SpreadsheetGrid";
import type { WorkbookPreview } from "./spreadsheetModel";
import type { FilePlace } from "../lib/viewers";
import "./spreadsheetPreview.css";

export default function SpreadsheetPreview({ threadId, path, refreshKey = "", at }: {
  threadId: string;
  path: string;
  refreshKey?: string;
  /** The worksheet, and the cell in it, to open at. */
  at?: FilePlace;
}) {
  const [requested, setRequested] = useState<string | null>(at?.sheet ?? null);
  const asked = at?.sheet ? `${at.asked ?? 0}:${at.sheet}` : "";
  const [shownAsked, setShownAsked] = useState(asked);
  // The cell asked for is selected once; a sheet read again after a turn keeps the person's own.
  const [focused, setFocused] = useState<string | true>("");
  if (asked !== shownAsked) {
    setShownAsked(asked);
    if (at?.sheet) setRequested(at.sheet);
  }
  const [loaded, setLoaded] = useState<WorkbookPreview | null>(null);
  useViewerContent(threadId, path, loaded, loaded?.fileRevision);
  const [loading, setLoading] = useState(true);
  // Asking again for a sheet whose read failed is a new read, though the sheet is the same.
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState<string | true>("");
  useEffect(() => {
    const abort = new AbortController();
    const params = new URLSearchParams({ thread_id: threadId, path });
    if (requested !== null) params.set("sheet", requested);
    async function load() {
      setLoading(true);
      setError("");
      try {
        const response = await fetch(`/api/attachment/xlsx?${params}`, { method: "POST", signal: abort.signal });
        const data: WorkbookPreview = await response.json();
        if (!response.ok) throw new Error(data.error);
        if (!abort.signal.aborted) {
          setLoaded(data);
          if (!data.sheet && requested !== null) setRequested(null);
        }
      } catch (failure) {
        if (!abort.signal.aborted) setError(failure instanceof Error && failure.message.startsWith("This workbook")
          ? failure.message : true);
      } finally {
        if (!abort.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => abort.abort();
  }, [path, threadId, refreshKey, requested, attempt]);

  return <section className="spreadsheet-preview" aria-label={filesCopy("excel")} aria-busy={loading}>
    {loading && !loaded && <div className="spreadsheet-status" role="status">{filesCopy("excelLoading")}</div>}
    {error && <div className="spreadsheet-status" role="status">{error === true ? filesCopy("workbookError") : error}</div>}
    {!loading && !error && !loaded?.sheet && <div className="spreadsheet-status">{filesCopy("noSheets")}</div>}
    {loaded?.sheet && !error && <SpreadsheetGrid key={loaded.sheet.name} sheet={loaded.sheet} focus={at?.sheet === loaded.sheet.name && asked !== focused ? at : undefined} onFocused={() => setFocused(asked)} />}
    {!!loaded?.sheets.length && (
      <div className="spreadsheet-footer">
        <div className="spreadsheet-tabs" aria-label={filesCopy("sheets")}>
          {loaded.sheets.map((name) => <button
            type="button" key={name} aria-pressed={loaded.sheet?.name === name}
            aria-busy={loading && requested === name}
            onClick={() => { if (error) setAttempt((n) => n + 1); if ((requested ?? loaded.sheet?.name) !== name || error) setRequested(name); }}
          >{name}</button>)}
        </div>
        {loading && <span className="spreadsheet-note" role="status">{filesCopy("loadingShort")}</span>}
      </div>
    )}
  </section>;
}
