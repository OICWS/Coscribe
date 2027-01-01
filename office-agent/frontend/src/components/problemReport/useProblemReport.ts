import { useCallback, useEffect, useState } from "react";

/** What the crash screen caught. The server keeps only its type and places in Coscribe's own code. */
export interface WindowCrash {
  name: string;
  stack: string;
}

/** One made report: the file, its text for the screen, and the words it was made with. */
interface Made {
  words: string;
  file: Blob;
  text: string;
}

const TYPING_PAUSE_MS = 400;
const WINDOW_ERRORS = new Set([
  "Error", "AggregateError", "DOMException", "EvalError", "RangeError",
  "ReferenceError", "SyntaxError", "TypeError", "URIError",
]);

// The message and paths in a stack can be private even on the way to the local server.
// Match Vite's entry and chunk names here. The server checks which scripts this build ships.
function crashDetails({ name, stack }: WindowCrash): WindowCrash {
  const lines = stack.slice(0, 20_000);
  const react = lines.match(/Minified React error #\d{1,3};/)?.[0];
  const places: string[] = [];
  for (const [, origin, place] of lines.matchAll(/(https?:\/\/[^/\s]+)\/static\/(app(?:-[\w-]+)?\.js:\d{1,7}:\d{1,7})\b/g)) {
    if (origin === location.origin) places.push(place);
    if (places.length === 12) break;
  }
  return { name: WINDOW_ERRORS.has(name) ? name : "other", stack: [react, ...places].filter(Boolean).join("\n") };
}

async function makeReport(words: string, check: boolean, crash?: WindowCrash): Promise<Made> {
  const res = await fetch("/api/problem-report", {
    method: "POST",
    mode: "same-origin",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ words, check, crash }),
  });
  if (!res.ok) throw new Error("Report unavailable");
  const file = await res.blob();
  // Blob.text() silently replaces bad UTF-8 and drops a leading BOM. Preserve it so
  // JSON.parse rejects it instead of saving bytes missing from the preview.
  const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer());
  if (JSON.parse(text)?.format !== "coscribe-problem-report/1") throw new Error("Unexpected report");
  return { words, file, text };
}

/** The report on the app itself (decision 0102), made again when `words` change. `check` looks at this
 * computer again for the first one; without it the report repeats what `/doctor` last found. */
export function useProblemReport(words: string, check: boolean, crash?: WindowCrash) {
  const [made, setMade] = useState<Made | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // The crash screen passes a new object each time it draws.
  const [caught] = useState(() => crash && crashDetails(crash));
  const first = made === null;
  const current = made?.words === words;

  useEffect(() => {
    if (current) return;
    let live = true;
    const timer = setTimeout(
      () => {
        makeReport(words, check && first, caught)
          .then((next) => {
            if (!live) return;
            setMade(next);
            setFailed(false);
          })
          .catch(() => live && setFailed(true));
      },
      first ? 0 : TYPING_PAUSE_MS,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [words, attempt, current, first, check, caught]);

  return { made, failed, retry: useCallback(() => setAttempt((n) => n + 1), []) };
}
