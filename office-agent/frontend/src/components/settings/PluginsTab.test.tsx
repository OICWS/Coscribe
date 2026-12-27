// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { BuiltinPlugin, InstalledPluginInfo, SkillInfo } from "../../types/plugins";
import { setLocale } from "../../lib/i18n";
import { PluginsTab } from "./PluginsTab";

const componentNames = ["crm", "mail", "summary", "reviewer", "prepare", "save"];
const kit: InstalledPluginInfo = {
  source_id: "local/toolkit", origin: "local", name: "toolkit", description: "Work kit", tools: [],
  source: "custom", author: "Author", unused: [], version: "1.1", license: "MIT",
  components: (["connector", "mcp", "skill", "agent", "command", "hook"] as const).map((kind, i) =>
    ({ kind, name: componentNames[i], description: "Description " + i })),
};
const sameName = (source: string): SkillInfo => ({
  source_id: source, source: "custom", origin: "local", name: "shared", description: "Shared",
  plugin: null, plugin_info: null, conflict: true, enabled: false, updated: "2026-12-14",
});

const box = document.createElement("div");
let root: ReturnType<typeof createRoot>;
let requests: { method: string; path: string; body: unknown }[];
let computer: BuiltinPlugin;
let chosen: string;
const render = (filter: "all" | "connectors" | "skills" = "all", start: string | null = null) =>
  act(async () => root.render(<PluginsTab initialFilter={filter} start={start}
    onCreateSkill={vi.fn()} onOpenBrowser={vi.fn()} onOpenWorkspaces={vi.fn()} />));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  root = createRoot(box);
  chosen = "a";
  computer = { id: "computer-use", enabled: false, tools: [] };
  requests = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ path, method: init?.method ?? "GET", body });
    switch (path) {
      case "/api/skills": return Response.json([
        { ...sameName("local/toolkit/skills/summary"), name: "summary", conflict: false, plugin: "toolkit", plugin_info: kit },
        ...["a", "b"].map((source) => ({ ...sameName(source), selected: chosen === source })),
      ]);
      case "/api/skills/packages": return Response.json([kit, { ...kit, name: "declarations", source_id: "declarations", components: kit.components?.slice(0, 1) }]);
      case "/api/skills/builtins": return Response.json([{ id: "browser", enabled: true, tools: ["open"] }, computer]);
      case "/api/skills/builtins/computer-use/enabled":
        computer = { ...computer, enabled: body.enabled };
        return Response.json(computer);
      case "/api/skills/shared/select":
        chosen = body.source_id;
        return Response.json({ source_id: chosen });
      case "/api/skills/shared/files?source_id=b": return Response.json({ files: ["SKILL.md"] });
      case "/api/skills/shared/files/SKILL.md?source_id=b": return Response.json({ content: "From B" });
      case "/api/skills/shared/enabled?source_id=b": return Response.json({ enabled: body.enabled });
      case "/api/skills/toolkit/files?plugin=true&source_id=local%2Ftoolkit": return Response.json({ files: ["LICENSE.txt"] });
      case "/api/skills/toolkit/files/LICENSE.txt?plugin=true&source_id=local%2Ftoolkit": return Response.json({ content: "license text" });
      case "/api/tools": return Response.json({ tools: [] });
      case "/api/mcp/catalog": return Response.json([{ name: "provider", title: "Service", description: "Hosted service", server_url: "https://example.com" }]);
      case "/api/mcp/servers": return Response.json({ personal: { connected: true, tools: [] } });
      case "/api/mcp/oauth-apps": return Response.json({ saved: [], redirect_uri: "" });
      case "/api/skills/plugins":
      case "/api/skills/sources": return Response.json([]);
      default: return Response.json({ error: "unexpected request" }, { status: 404 });
    }
  });
});

afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
  setLocale("en");
});

const buttons = (name: string) => [...box.querySelectorAll("button")].filter((b) =>
  (b.getAttribute("aria-label") ?? b.textContent) === name);
const press = (name: string, index = 0) => act(async () => buttons(name)[index].click());

it("lists a mixed plugin once under each matching filter, shows its components and scopes file access to the folder", async () => {
  await render();
  expect(buttons("Open toolkit")).toHaveLength(1);
  expect(buttons("Open Browser")).toHaveLength(1);
  expect(buttons("Open personal")).toHaveLength(1);
  await press("Skills");
  expect(buttons("Open Browser")).toHaveLength(0);
  expect(buttons("Open personal")).toHaveLength(0);
  expect(buttons("Open declarations")).toHaveLength(0);
  expect(buttons("Open toolkit")).toHaveLength(1);
  await press("Connectors");
  expect(buttons("Open shared")).toHaveLength(0);
  expect(buttons("Open declarations")).toHaveLength(1);
  await press("Open toolkit");
  for (const name of componentNames) expect(box.textContent).toContain(name);
  expect(box.textContent).toContain("Declared only");
  await press("Contents");
  expect(box.textContent).toContain("license text");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("never targets the active copy when inspecting the other source and only selects on request", async () => {
  await render("skills");
  await press("Open shared", 1);
  expect(box.querySelector('[role="switch"]')).toBeNull();
  expect(buttons("Options for shared")).toHaveLength(0);
  expect(requests.filter((r) => r.path.includes("/shared/")).map((r) => r.path)).toEqual([
    "/api/skills/shared/files?source_id=b", "/api/skills/shared/files/SKILL.md?source_id=b",
  ]);
  await press("Use this source");
  expect(requests.filter((r) => r.method !== "GET")).toEqual([
    { method: "POST", path: "/api/skills/shared/select", body: { source_id: "b" } },
  ]);
  expect(box.textContent).toContain("Selected source");
  await act(async () => box.querySelector<HTMLButtonElement>('[role="switch"]')!.click());
  expect(requests.some((r) => r.path === "/api/skills/shared/enabled?source_id=b" && r.method === "POST")).toBe(true);
});

it("keeps computer control separate from browser settings and labels it as an experiment in both languages", async () => {
  await render();
  await press("Open Computer Use");
  expect(box.querySelector('[role="switch"]')?.getAttribute("aria-checked")).toBe("false");
  await press("Safety and access");
  expect(box.textContent).toContain("separate authorization");
  setLocale("zh-CN");
  await render();
  expect(box.textContent).toContain("无法控制本机");
  await press("启用");
  expect(requests.filter((r) => r.method === "POST")).toEqual([
    { method: "POST", path: "/api/skills/builtins/computer-use/enabled", body: { enabled: true } },
  ]);
  expect(box.querySelector('[role="switch"]')?.getAttribute("aria-checked")).toBe("true");
});

it("opens the connector catalog page directly from the chat deep link without connecting", async () => {
  await render("connectors", "provider");
  expect(box.querySelector("h2")?.textContent).toBe("Service");
  expect(buttons("Connect")).toHaveLength(1);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});
