// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { addComment, type SlideComment } from "../../lib/slideComments";
import { SlideComments, useSlideComments } from "./SlideComments";

afterEach(() => vi.unstubAllGlobals());

function panel() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  const saved = vi.fn();
  let api!: ReturnType<typeof useSlideComments>;
  function Panel({ path }: { path: string }) {
    api = useSlideComments("demo", path, "r1", saved);
    return <>
      <output>{api.failed}</output>
      <SlideComments threadId="demo" path={path} deckName={path} slideNumber={1}
        slide={{ name: "1.svg", kind: "page", notes: "", transition: null, background: null, elements: [] }}
        store={api} commenting={false} showResolved={false} />
    </>;
  }
  return {
    render: (path: string) => act(async () => root.render(<Panel key={path} path={path} />)),
    api: () => api, saved,
    pin: () => host.querySelector("button")?.getAttribute("aria-label"),
    error: () => host.querySelector("output")?.textContent,
    close: () => act(() => root.unmount()),
  };
}

function responses() {
  const reads: ((snapshot: SlideComment[] | Error) => void)[] = [];
  const records = new Map<string, SlideComment[]>();
  let writes = 0;
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      const row = { ...JSON.parse(String(init.body)), id: "n1", resolved: false, replies: [], author: "Alex" };
      records.set(row.path, [...records.get(row.path) ?? [], row]);
      writes++;
      return Promise.resolve(Response.json(row));
    }
    return new Promise<Response>((resolve, reject) => {
      reads.push((snapshot) => snapshot instanceof Error ? reject(snapshot) : resolve(Response.json(snapshot)));
    });
  });
  return { reads, records, writes: () => writes };
}

it.each(["empty", "error"])("keeps a saved pin after a late %s read", async (late) => {
  const server = responses(), view = panel(), path = "sales.pptx";
  try {
    await view.render(path);
    let save!: Promise<boolean>;
    await act(async () => {
      save = view.api().act(addComment("demo", { path, slide: "1", x: 0.2, y: 0.4,
        element: "", text: "Approved budget", sent: false }));
    });
    expect(server.reads).toHaveLength(2);
    await act(async () => { server.reads[1](server.records.get(path)!); await save; });
    expect(view.pin()).toContain("Approved budget");
    await act(async () => server.reads[0](late === "empty" ? [] : new Error("Old read failed")));
    expect(view.pin()).toContain("Approved budget");
    expect(view.error()).toBe("");
    expect(server.records.get(path)).toHaveLength(1);
    expect([server.reads.length, server.writes(), view.saved.mock.calls.length]).toEqual([2, 1, 1]);
  } finally { view.close(); }
});

it("shows the current error, recovers on refresh and ignores a prior deck's late result", async () => {
  const server = responses(), view = panel();
  try {
    await view.render("older.pptx");
    await view.render("current.pptx");
    await act(async () => server.reads[1](new Error("Current read failed")));
    expect(view.error()).toContain("Current read failed");
    await act(async () => server.reads[0]([]));
    expect(view.error()).toContain("Current read failed");
    let retry!: Promise<void>;
    await act(async () => { retry = view.api().refresh(); });
    await act(async () => { server.reads[2]([]); await retry; });
    expect(view.error()).toBe("");
    expect([server.reads.length, server.writes()]).toEqual([3, 0]);
  } finally { view.close(); }
});
