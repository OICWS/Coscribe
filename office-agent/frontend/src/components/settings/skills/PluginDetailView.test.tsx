// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { setLocale } from "../../../lib/i18n";
import { InstalledPluginView } from "./InstalledPluginView";
import { ComponentGroups } from "./ComponentGroups";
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
    await click("Brief");
    await click(path);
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

it("starts with the readme, expands several components and follows only listed paths", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const details = Array.from({ length: 6 }, (_, n) => ({
    name: "Skill " + n, path: "skills/task-" + n + "/SKILL.md", description: "Purpose " + n,
  }));
  const files = ["LICENSE", ...details.map((part) => part.path), "README.md", "commands/plan.md"];
  const oldSkills = ["legacy", "ambiguous"].map((name) => ({ name, description: "" }));
  files.push("legacy/SKILL.md", "a/ambiguous/SKILL.md", "b/ambiguous/SKILL.md");
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (path: string) => {
    requests.push(path);
    return Response.json(path.endsWith("/kit") ? {
      id: "kit", title: "Example", author: "Studio", version: "3", repo: "studio/kit", commit: "abc",
      skills: [...details, ...oldSkills].map((part) => part.name), skill_details: [...details, ...oldSkills], files, components: [
        { kind: "command", name: "plan", path: "commands/plan.md" },
        { kind: "agent", name: "editor", path: "agents/missing.md", model: "default" },
      ],
    } : { error: "Try later" });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const find = (label: string) => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith(label));
  const click = (label: string) => act(async () => find(label)!.click());
  try {
    await act(async () => root.render(<PluginDetailView id="kit" onBack={vi.fn()} onAdded={vi.fn()} />));
    expect(find("Skills")).toBeUndefined();
    expect(box.querySelector("aside")?.textContent).toContain("Studio");
    expect(find("Skill 5")).toBeUndefined();
    await click("Show all");
    await click("Skill 0");
    await click("Skill 5");
    expect(find(details[0].path)).toBeTruthy();
    expect(find(details[5].path)).toBeTruthy();
    await click("legacy");
    await click("ambiguous");
    expect(find("legacy/SKILL.md")).toBeDefined();
    expect(find("a/ambiguous/SKILL.md")).toBeUndefined();
    expect(find("b/ambiguous/SKILL.md")).toBeUndefined();
    await click("editor");
    expect(box.textContent).toContain("default");
    expect(find("agents/missing.md")).toBeUndefined();
    expect(requests).toHaveLength(1);
    await click("Files");
    expect(requests.at(-1)).toBe("/api/skills/plugins/kit/files/README.md");
    expect(find("Export")).toBeUndefined();
    await click("Overview");
    expect(find(details[5].path)).toBeTruthy();
    await click("/plan");
    await click("commands/plan.md");
    expect(requests.at(-1)).toBe("/api/skills/plugins/kit/files/commands/plan.md");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("keeps the two same-named skills tied to their own file and exports only the selected package", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const source = "user///notes";
  const parts = ["east", "west"].map((dir) => ({
    name: "brief", description: dir, path: "skills/" + dir + "/SKILL.md", kind: "skill" as const,
  }));
  const info = { name: "Notes", source_id: source, version: "1.0", description: "", author: "", components: parts, unused: [], tools: [] };
  const skills = parts.map(({ name, description }) => ({
    name, identity: "notes:" + description + ":brief", conflict: true, description, source: "custom" as const, enabled: true,
    updated: "", plugin: "Notes", plugin_info: info, package_id: source, source_id: source + "/skills/" + description,
  }));
  const query = "?plugin=true&source_id=user%2F%2F%2Fnotes";
  const requests: string[] = [];
  let attempt = 0;
  vi.stubGlobal("fetch", async (url: string) => {
    requests.push(url);
    if (url.endsWith("/files" + query)) return Response.json({ files: [parts[1].path, "README.md"] });
    if (url.endsWith("/export" + query)) return Response.json({ error: "Offline" }, { status: 503 });
    if (!attempt++) return Response.json({ error: "Unavailable" });
    return Response.json({ content: "# West\n\n![Badge](https://example.invalid/badge)" });
  });
  const box = document.createElement("div");
  const root = createRoot(box);
  const onOpenSkill = vi.fn();
  const button = (name: string) => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith(name) || b.getAttribute("aria-label") === name);
  const click = (name: string) => act(async () => button(name)!.click());
  try {
    await act(async () => root.render(<InstalledPluginView
      entry={{ kind: "plugin", info, skills, updated: "", enabled: true, source: "custom" }}
      connectors={[]} backLabel="Plugins" onOpenSkill={onOpenSkill} onBack={vi.fn()}
      onConnector={vi.fn()} onCustom={vi.fn()} onToggle={vi.fn()} onRemove={vi.fn()} />));
    await click("notes:west:brief");
    expect(button(parts[0].path)).toBeUndefined();
    await click("Open notes:west:brief");
    expect(onOpenSkill).toHaveBeenCalledWith(skills[1]);
    await click(parts[1].path);
    const file = "/api/skills/Notes/files/" + parts[1].path + query;
    expect(requests).toEqual(["/api/skills/Notes/files" + query, file]);
    expect(button("Files")?.textContent).toContain("2");
    await click("Retry");
    await act(() => vi.dynamicImportSettled());
    expect(requests.at(-1)).toBe(file);
    expect(box.querySelector("h1")?.textContent).toBe("West");
    expect(box.querySelector("img")).toBeNull();
    await click("Export as .zip");
    expect(requests.at(-1)).toBe("/api/skills/Notes/export" + query);
    expect(box.querySelector('[role="alert"]')?.textContent).toContain("Export failed");
    await click("Overview");
    await click("notes:east:brief");
    await click(parts[0].path);
    expect(box.querySelector('[role="alert"]')?.textContent).toContain("Choose a file");
    expect(requests).toHaveLength(4);

    // A partial refresh can temporarily leave only the other namesake in the component list.
    await act(async () => root.render(<ComponentGroups skills={skills} items={[parts[0]]} onFile={vi.fn()} />));
    await click("notes:west:brief");
    expect(button(parts[0].path)).toBeUndefined();
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("shows catalog information without inheriting a different saved connection's tools", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const writeText = vi.fn();
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  const tools = Array.from({ length: 7 }, (_, n) => "document-" + n);
  const catalogEntry = { name: "desk", server_url: "https://desk.example/mcp", description: "", auth: "oauth" as const, tools };
  const serverInfo = { server_url: "https://other.example/private", connected: true,
    tools: [{ name: "unrelated", title: "private", description: "", read_only: true, policy: "ask" as const }] };
  const box = document.createElement("div");
  const root = createRoot(box);
  const open = vi.fn();
  const click = (label: string) => act(async () => [...box.querySelectorAll("button")].find((b) =>
    b.getAttribute("aria-label") === label || b.textContent === label)!.click());
  try {
    await act(async () => root.render(<ComponentGroups items={[{ kind: "connector", name: "Connect", catalog: "desk", description: "" }]}
      onDeclaration={open} connectors={[{ name: "desk", title: "Desk", catalogEntry, serverInfo }]} />));
    await click("Details for Connect");
    expect(box.textContent).toContain("https://desk.example/mcp");
    const copyAddress = () => act(async () => box.querySelector<HTMLButtonElement>('button[title="Copy displayed address"]')!.click());
    await copyAddress();
    expect(writeText).toHaveBeenLastCalledWith("https://desk.example/mcp");
    expect(box.textContent).toContain("Sign-in");
    expect(box.textContent).not.toContain("document-6");
    await click("Show all 7");
    expect(box.textContent).toContain("document-6");
    expect(box.textContent).not.toContain("unrelated");
    expect(box.textContent).not.toContain("other.example");
    expect(open).not.toHaveBeenCalled();

    await act(async () => root.render(<ComponentGroups items={[{ kind: "connector", name: "Connect", server: "desk", description: "" }]}
      onConnector={open} connectors={[{ name: "desk", title: "Desk", catalogEntry, serverInfo }]} />));
    expect(box.textContent).toContain("https://other.example");
    await copyAddress();
    expect(writeText).toHaveBeenLastCalledWith("https://other.example");
    expect(writeText).toHaveBeenCalledTimes(2);
    expect(box.textContent).not.toContain("/private");
    expect(box.textContent).toContain("unrelated");
    expect(box.textContent).not.toContain("document-0");
    expect(open).not.toHaveBeenCalled();
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
