// @vitest-environment jsdom
import { act, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { useArtifactMenuAction } from "./useArtifactMenuAction";

function gate() {
  let resolve!: (value: string) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<string>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

it.each(["refuse", "succeed"] as const)("keeps a closed menu's action alive until it can %s", async (outcome) => {
  const close = vi.fn(), done = vi.fn(), held = gate(), job = vi.fn(() => held.promise);
  const root = createRoot(document.createElement("div"));
  let menu!: ReturnType<typeof useArtifactMenuAction>;
  function Harness() {
    const current = useArtifactMenuAction(close);
    useEffect(() => { menu = current; });
    return null;
  }
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  try {
    await act(async () => root.render(<Harness />));
    let finished!: Promise<void>;
    await act(async () => {
      menu.closeMenu();
      finished = menu.run(job, done);
      void menu.run(job, done);
    });
    expect(close).not.toHaveBeenCalled();
    expect(job).toHaveBeenCalledTimes(1);
    await act(async () => {
      if (outcome === "refuse") held.reject(new Error("Cannot duplicate that item"));
      else held.resolve("the copy");
      await finished;
    });
    if (outcome === "refuse") {
      expect(menu.failure).toBe("Cannot duplicate that item");
      expect(done).not.toHaveBeenCalled();
      expect(close).not.toHaveBeenCalled();
      await act(async () => menu.dismiss());
    } else {
      expect(done).toHaveBeenCalledExactlyOnceWith("the copy");
    }
    expect(close).toHaveBeenCalledTimes(1);
  } finally {
    await act(async () => root.unmount());
    vi.unstubAllGlobals();
  }
});
