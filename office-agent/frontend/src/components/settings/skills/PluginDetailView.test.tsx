// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { PluginDetailView } from "./PluginDetailView";

it("uses the repository path for a skill whose display name differs from the folder", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const path = "skills/weekly-brief/SKILL.md";
  const paths: string[] = [];
  let commit = "c0ffee";
  vi.stubGlobal("fetch", async (url: string) => {
    paths.push(url);
    if (url === "/api/skills/plugins/test") return Response.json({
      id: "test", source: "test/repo", commit, title: "Team kit", files: ["skills/another/SKILL.md", path],
      skills: ["Brief"], skill_details: [{ name: "Brief", description: "Weekly notes", path }],
      installed: false, updated: "2026-12-02", author: "Test", repo: "test/repo",
    });
    return Response.json({ error: "Unavailable" });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const click = (label: string) => act(async () => [...box.querySelectorAll("button")].find((button) => button.textContent?.startsWith(label))!.click());
  try {
    await act(async () => root.render(<PluginDetailView id="test" onBack={vi.fn()} onAdded={vi.fn()} />));
    await click("Skills");
    await click("Brief");
    expect(paths).toEqual(["/api/skills/plugins/test", "/api/skills/plugins/test/files/" + path + "?commit=c0ffee"]);
    commit = "abc123";
    await click("Add");
    expect(paths).toContain("/api/skills/plugins/test?commit=c0ffee");
    expect(paths).toContain("/api/skills/plugins/test/files/" + path + "?commit=abc123");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
