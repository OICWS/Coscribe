import { useEffect, useState } from "react";
import { designFileUrl } from "../../lib/artifacts";

/** A finished tool or turn is a reason to check the served pages. Only a
 * different revision should replace a running frame and its private state. */
export function useDesignVersions(threadId: string, paths: string[], refreshKey: string) {
  const [versions, setVersions] = useState(new Map<string, string>());
  const files = JSON.stringify(paths);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const check = async (path: string) => {
      try {
        const url = designFileUrl(threadId, path, "") + "&revision_only=true";
        const response = await fetch(url, { signal });
        if (response.ok) return (await response.json()).revision as string;
        if (response.status === 404 || response.status === 413) return String(response.status);
      } catch {
        // Keep a working frame on transient failures. The next tool checks again.
      }
      return undefined;
    };
    const names: string[] = JSON.parse(files);
    void Promise.all(names.map(check)).then(revisions => {
      if (signal.aborted) return;
      setVersions(previous => new Map(names.map((path, i) => [path, revisions[i] ?? previous.get(path) ?? ""])));
    });
    return () => controller.abort();
  }, [threadId, files, refreshKey]);
  return versions;
}
