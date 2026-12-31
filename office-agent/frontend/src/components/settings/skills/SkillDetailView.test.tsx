// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { SkillDetailView } from "./SkillDetailView";

it("retries a standalone folder and reads and exports the chosen skill by its qualified identity", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const skill = {
    name: "brief", identity: "local:brief", source: "custom" as const, source_id: "user///brief",
    description: "Draft notes", enabled: true, updated: "2026-10-10", plugin: null, plugin_info: null,
  };
  const source = "?source_id=user%2F%2F%2Fbrief";
  const base = "/api/skills/local%3Abrief/";
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    requests.push(url);
    if (requests.length === 1) return Response.json({ error: "Unavailable" }, { status: 503 });
    if (url === base + "files" + source) return Response.json({ files: ["README.md", "SKILL.md"] });
    if (url === base + "export" + source) return Response.json({ error: "Offline" }, { status: 503 });
    return Response.json({ content: "---\r\nname: brief\r\n---\r\n# Brief\n\n$x^2$ costs $150.\n\n![Logo](https://example.invalid/logo)\n\n[Docs](https://example.org/)" });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const button = (name: string) => [...box.querySelectorAll("button")].find((b) =>
    b.title === name || b.textContent?.startsWith(name));
  const click = (name: string) => act(async () => button(name)!.click());
  try {
    await act(async () => root.render(<SkillDetailView skill={skill} backLabel="Plugins"
      onBack={vi.fn()} onToggle={vi.fn()} onRemove={vi.fn()} />));
    await click("Files");
    expect(button("Retry")).toBeDefined();
    await click("Retry");
    await act(() => vi.dynamicImportSettled());
    expect(requests).toEqual([base + "files" + source, base + "files" + source, base + "files/SKILL.md" + source]);
    expect(box.querySelector('[aria-current="true"]')?.textContent).toBe("SKILL.md");
    expect(box.textContent).toContain("Oct 10");
    expect(box.querySelector("h1")?.textContent).toBe("Brief");
    expect(box.textContent).not.toContain("name: brief");
    expect(box.querySelector("img")).toBeNull();
    expect(box.querySelector(".katex")).toBeTruthy();
    expect(box.querySelector("a")?.getAttribute("rel")).toContain("noreferrer");
    await click("Source");
    await act(() => vi.dynamicImportSettled());
    expect(box.textContent).toContain("name: brief");
    expect(box.querySelector('[class*="--code-property"]')?.textContent).toBe("name");
    expect([...box.querySelectorAll('[class*="--code-function"]')].map((part) => part.textContent).join("")).toContain("Brief");
    await click("Export as .zip");
    expect(requests.at(-1)).toBe(base + "export" + source);
    expect(box.querySelector('[role="alert"]')?.textContent).toContain("Export failed");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
