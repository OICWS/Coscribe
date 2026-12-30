// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { setLocale } from "../../../lib/i18n";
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

it("shows the pinned package repository, folder and license and uses both pins for files and Add", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const commit = "a".repeat(40);
  const paths: string[] = [];
  const plugin = {
    id: "notes", source: "market/list", source_path: "plugins/notes", repo: "team/notes", commit,
    revision: "original:" + commit, updated: "", title: "Notes", skills: ["tidy"], skill_details: [],
    files: ["skills/tidy/SKILL.md"], license: "MIT", license_file: "LICENSE.md",
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    paths.push(url);
    if (url.endsWith("/resolve") && init?.method === "POST") return Response.json(plugin);
    if (url === "/api/skills/plugins/notes") return Response.json(paths.length === 1 ? { status: "pending" } : plugin);
    if (url.includes("/files/")) return Response.json({ error: "No preview" });
    return Response.json({ added: ["tidy"] });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const press = (name: string) => act(async () => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith(name))!.click());
  try {
    await act(async () => root.render(<PluginDetailView id="notes" onBack={vi.fn()} onAdded={vi.fn()} />));
    expect(paths).toEqual(["/api/skills/plugins/notes", "/api/skills/plugins/notes/resolve"]);
    expect(box.textContent).toContain("market/list");
    expect(box.textContent).toContain("team/notes");
    expect(box.textContent).toContain("plugins/notes");
    expect(box.textContent).toContain(commit);
    expect(box.textContent).toContain("MIT");
    expect(box.querySelector("a[href*='/blob/']")?.getAttribute("href")).toBe(`https://github.com/team/notes/blob/${commit}/LICENSE.md`);
    await press("Files");
    expect(paths).toContain("/api/skills/plugins/notes/files/skills/tidy/SKILL.md?commit=original%3A" + commit);
    await press("Add");
    expect(paths).toContain("/api/skills/plugins/notes?commit=original%3A" + commit);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("keeps unsupported commands visible and retries an unavailable entry without adding it", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const requests: string[] = [];
  let status = "command";
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    requests.push(init?.method ?? "GET");
    return Response.json({
      id: "sample", title: "Sample", source: "market/list", repo: "team/notes", status, source_path: status === "command" ? undefined : "",
      skills: [], skill_details: [], files: [], updated: "2026-12-01",
    });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const render = () => act(async () => root.render(<PluginDetailView key={status} id="sample" onBack={vi.fn()} onAdded={vi.fn()} />));
  try {
    await render();
    expect(box.textContent).toContain("command");
    expect(box.textContent).not.toContain("Retry");
    expect(box.textContent).not.toContain("Add");
    setLocale("zh-CN");
    await render();
    expect(box.textContent).toContain("未执行");
    status = "pin_failed";
    await render();
    expect(box.textContent).toContain("固定");
    status = "unreadable";
    await act(async () => [...box.querySelectorAll("button")].find((b) => b.textContent === "重试")!.click());
    expect(box.textContent).toContain("无法读取");
    expect(requests).toEqual(["GET", "GET", "POST"]);
  } finally {
    act(() => root.unmount());
    setLocale("en");
    vi.unstubAllGlobals();
  }
});
