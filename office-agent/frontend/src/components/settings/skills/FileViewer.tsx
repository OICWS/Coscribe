import { sk } from "../../../lib/skillsCopy";
import { lazy, Suspense, useEffect, useEffectEvent, useState, type ReactNode } from "react";
import { DocumentSkeleton } from "../../Skeleton";
import type { SkillFileContentResult } from "../../../types/plugins";
import { CodeIcon, EyeIcon } from "../../icons";
import { PREVIEWABLE, extension } from "./helpers";

const PluginMarkdown = lazy(() => import("./PluginMarkdown"));

function CodeView({ text, path }: { text: string; path: string }) {
  const code = text.replace(/\r\n/g, "\n").replace(/\n$/, "");
  const [lines, setLines] = useState<ReactNode[]>(() => code.split("\n"));
  useEffect(() => {
    let cancelled = false;
    // Source stays readable while a language loads or if it is unavailable.
    import("./highlightSource").then((module) => module.highlightSource(code, path))
      .then((result) => { if (result && !cancelled) setLines(result); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [code, path]);
  return (
    <div className="font-mono text-[13px] leading-6">
      {lines.map((line, index) => (
        <div key={index} className="flex">
          <span className="w-10 shrink-0 select-none pr-4 @max-[18rem]:w-6 @max-[18rem]:pr-1.5 text-right tabular-nums text-[var(--muted)]">{index + 1}</span>
          <span className="min-w-0 flex-1 whitespace-pre-wrap break-words border-l border-[var(--border)] pl-4 @max-[18rem]:pl-1.5">
            {line || " "}
          </span>
        </div>
      ))}
    </div>
  );
}

export function FileViewer({
  path,
  load,
}: {
  path: string;
  load: (path: string) => Promise<SkillFileContentResult>;
}) {
  const loadFile = useEffectEvent(load);
  const [attempt, retry] = useState(0);
  const [content, setContent] = useState<SkillFileContentResult | null>(null);
  const [mode, setMode] = useState<"preview" | "code">("preview");
  const previewable = PREVIEWABLE.has(extension(path));
  const markdown = extension(path) === "md";

  useEffect(() => {
    let cancelled = false;
    if (previewable) {
      loadFile(path)
        .catch(() => ({ error: sk("readError") }))
        .then((result) => !cancelled && setContent(result));
    }
    return () => {
      cancelled = true;
    };
  }, [path, previewable, attempt]);

  const segment = (active: boolean) =>
    `flex h-7 w-8 items-center justify-center rounded-md ${
      active ? "bg-[var(--bg)] text-[var(--fg)] shadow-sm ring-1 ring-[var(--border)]" : "text-[var(--muted)] hover:text-[var(--fg)]"
    }`;
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex min-h-12 shrink-0 flex-wrap items-center justify-between gap-2 px-3 py-2 @xl:px-5">
        <span title={path} className="min-w-0 flex-1 basis-28 truncate font-mono text-sm text-[var(--muted)]">/{path}</span>
        {markdown && (
          <div className="ml-auto flex shrink-0 rounded-lg bg-[var(--card-bg)] p-0.5">
            <button type="button" title={sk("preview")} aria-pressed={mode === "preview"} className={segment(mode === "preview")} onClick={() => setMode("preview")}>
              <EyeIcon className="h-4 w-4" />
            </button>
            <button type="button" title={sk("source")} aria-pressed={mode === "code"} className={segment(mode === "code")} onClick={() => setMode("code")}>
              <CodeIcon className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto px-3 pb-5 [overflow-wrap:anywhere] @xl:px-5">
        {!previewable && <p className="pt-10 text-center text-sm text-[var(--muted)]">{sk("noPreview")}</p>}
        {previewable && !content && <DocumentSkeleton label={sk("loading")} />}
        {content && "error" in content && <p role="alert" className="text-sm text-[var(--muted)]">
          {content.error} <button type="button" onClick={() => { setContent(null); retry(attempt + 1); }} className="text-[var(--accent)] underline">{sk("retry")}</button>
        </p>}
        {content && "content" in content &&
          (markdown && mode === "preview" ? (
            <Suspense fallback={<DocumentSkeleton label={sk("loading")} />}>
              <PluginMarkdown text={content.content} />
            </Suspense>
          ) : (
            <CodeView text={content.content} path={path} />
          ))}
      </div>
    </div>
  );
}
