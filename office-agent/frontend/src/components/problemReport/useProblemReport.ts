import { useCallback, useEffect, useState } from "react";
import { checkOk } from "../../lib/rest";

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

async function makeReport(words: string, check: boolean, crash?: WindowCrash): Promise<Made> {
  const res = await fetch("/api/problem-report", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ words, check, crash }),
  });
  await checkOk(res);
  const file = await res.blob();
  return { words, file, text: await file.text() };
}

/** The report on the app itself (decision 0102), made again when `words` change. `check` looks at this
 * computer again for the first one; without it the report repeats what `/doctor` last found. */
export function useProblemReport(words: string, check: boolean, crash?: WindowCrash) {
  const [made, setMade] = useState<Made | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // The crash screen passes a new object each time it draws.
  const [caught] = useState(crash);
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
