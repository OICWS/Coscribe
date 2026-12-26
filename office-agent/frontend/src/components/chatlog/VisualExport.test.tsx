// @vitest-environment jsdom
import { act, useRef } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { VisualExport } from "./VisualExport";

function Sample({ card }: { card: boolean }) {
  const body = useRef<HTMLDivElement>(null);
  return <section style={{ backgroundColor: "transparent" }}>
    <figure className={card ? "chat-chart" : undefined} style={{ backgroundColor: "rgb(36, 36, 36)" }}>
      <div ref={body}><svg width="20" height="20"><path fill="none" d="M1 1L2 2" /></svg></div>
      <VisualExport title="Fixture" body={body} />
    </figure>
  </section>;
}

it.each([true, false])("exports the spreadsheet surface only for a spreadsheet chart: %s", async (card) => {
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const create = vi.fn((_blob: Blob) => "blob:local-chart");
  vi.stubGlobal("URL", Object.assign(class {}, { createObjectURL: create, revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  try {
    await act(async () => root.render(<Sample card={card} />));
    const button = [...host.querySelectorAll("button")].find(el => el.textContent === "Download SVG")!;
    await act(async () => button.click());
    expect(create).toHaveBeenCalledOnce();
    const [blob] = create.mock.calls[0];
    const markup = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result)); reader.onerror = reject; reader.readAsText(blob);
    });
    expect(markup).toContain(card ? "background: rgb(36, 36, 36)" : "background: rgba(0, 0, 0, 0)");
    expect(markup).toContain('fill="none"');
  } finally { await act(async () => root.unmount()); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); }
});
