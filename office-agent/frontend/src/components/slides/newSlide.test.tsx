// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useSlideArranging } from "./useSlideArranging";
import { useSlideDeck } from "./useSlideDeck";

afterEach(() => vi.unstubAllGlobals());

function response() {
  let send!: (value: unknown) => void;
  const read = new Promise<Response>((resolve) => { send = (value) => resolve(Response.json(value)); });
  return { read, send };
}

it.each(["deck first", "parts first", "different page"])("New slide during the text save refresh (%s)", async (order) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const path = "talk.pptx";
  const preview = response();
  const parts = response();
  const insert = vi.fn();
  let first = true;
  vi.stubGlobal("fetch", async (url: string, options?: RequestInit) => {
    if (url.includes("/parts?")) return parts.read;
    if (url.endsWith("/arrange")) {
      insert(JSON.parse(String(options?.body)));
      return Response.json({ index: 1 });
    }
    if (!first) return preview.read;
    first = false;
    return Response.json({ version: "before", slides: [{ version: "old" }] });
  });
  let arranging!: ReturnType<typeof useSlideArranging>;
  const problem = vi.fn();
  function Panel({ saves }: { saves: number }) {
    const { deck, layoutDeck } = useSlideDeck("a", path, "editor", saves);
    arranging = useSlideArranging({
      threadId: "a", path, version: deck?.version ?? null, layoutDeck, onDone: vi.fn(), onProblem: problem,
    });
    return null;
  }
  const root = createRoot(document.createElement("div"));
  try {
    await act(async () => root.render(<Panel saves={0} />));
    await act(async () => root.render(<Panel saves={1} />));
    act(() => arranging.openNew(0));
    const deck = () => preview.send({ version: "after", slides: [{ version: "saved" }] });
    const source = () => parts.send({ source: "<section/>", version: order === "different page" ? "other" : "saved" });
    await act(async () => (order === "parts first" ? source : deck)());
    expect(arranging.dialog).toBeNull();
    await act(async () => (order === "parts first" ? deck : source)());
    if (order === "different page") {
      expect(arranging.dialog).toBeNull();
      expect(problem).toHaveBeenCalledWith(expect.stringMatching(/changed/));
      expect(insert).not.toHaveBeenCalled();
    } else {
      const title = arranging.dialog?.layouts.find((layout) => layout.name === "Title");
      expect(title).toBeDefined();
      await act(async () => arranging.pick(title!));
      expect(insert).toHaveBeenCalledWith(expect.objectContaining({ action: "insert", index: 0, version: "after", source: title!.source }));
    }
  } finally {
    act(() => root.unmount());
  }
});
