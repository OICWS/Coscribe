// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { InstalledPluginInfo, SkillInfo } from "../../types/plugins";
import { setLocale } from "../../lib/i18n";
import { BrowserTab } from "./BrowserTab";
import { PluginsTab } from "./PluginsTab";

const componentNames = ["crm", "mail", "summary", "reviewer", "prepare", "save"];
const kit: InstalledPluginInfo = {
  source_id: "local/toolkit", origin: "local", name: "toolkit", description: "Work kit", tools: [],
  source: "custom", author: "Author", unused: [], version: "1.1", license: "MIT",
  components: (["connector", "mcp", "skill", "agent", "command", "hook"] as const).map((kind, i) =>
    ({ kind, name: componentNames[i], server: i === 0 ? "personal" : undefined, description: "Description " + i })),
};
const sameName = (source: string): SkillInfo => ({
  source_id: source, source: "custom", origin: "local", name: "shared", description: "Shared",
  plugin: null, plugin_info: null, conflict: true, enabled: false, updated: "2026-12-14",
});

const box = document.createElement("div");
let root: ReturnType<typeof createRoot>;
let requests: { method: string; path: string; body: unknown }[];
const render = (filter: "all" | "connectors" | "skills" = "all", start: string | null = null) =>
  act(async () => root.render(<PluginsTab initialFilter={filter} start={start}
    onCreateSkill={vi.fn()} onOpenBrowser={vi.fn()} onOpenWorkspaces={vi.fn()} />));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  document.body.append(box);
  root = createRoot(box);
  requests = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ path, method: init?.method ?? "GET", body });
    switch (path) {
      case "/api/skills": return Response.json([
        { ...sameName("local/toolkit/skills/summary"), name: "summary", conflict: false, plugin: "toolkit", plugin_info: kit },
        ...["a", "b"].map((source) => ({ ...sameName(source), identity: source + ":shared" })),
      ]);
      case "/api/skills/packages": return Response.json([kit, { ...kit, name: "declarations", source_id: "declarations", components: [
        kit.components![0],
        { kind: "connector", name: "notes", catalog: "provider", path: ".mcp.json" },
        { kind: "connector", name: "remote", path: ".mcp.json", setup: true },
        { kind: "mcp", name: "runner", path: ".mcp.json", setup: true },
      ] }, { ...kit, name: "events", source_id: "events", components: [kit.components![5]], requirements: ["hooks"] }]);
      case "/api/skills/connector-setup?source_id=declarations&name=remote&path=.mcp.json&kind=connector":
        return Response.json({ server_url: "https://custom.example/mcp" });
      case "/api/skills/connector-setup?source_id=declarations&name=runner&path=.mcp.json&kind=mcp":
        return Response.json({ command: "demo", args: ["--dir", "My Files"] });
      case "/api/secrets": return Response.json({ secrets: [] });
      case "/api/skills/builtins": return Response.json([{ id: "browser", enabled: true, tools: ["open"] }]);
      case "/api/skills/b%3Ashared/files?source_id=b": return Response.json({ files: ["SKILL.md"] });
      case "/api/skills/b%3Ashared/files/SKILL.md?source_id=b": return Response.json({ content: "From B" });
      case "/api/skills/b%3Ashared/enabled?source_id=b": return Response.json({ enabled: body.enabled });
      case "/api/skills/toolkit/files?plugin=true&source_id=local%2Ftoolkit": return Response.json({ files: ["LICENSE.txt"] });
      case "/api/skills/toolkit/files/LICENSE.txt?plugin=true&source_id=local%2Ftoolkit": return Response.json({ content: "license text" });
      case "/api/tools": return Response.json({ tools: [] });
      case "/api/mcp/catalog": return Response.json([{ name: "provider", title: "Service", description: "Hosted service", server_url: "https://example.com" }]);
      case "/api/mcp/servers": return init?.method === "POST" ? Response.json({ rejected: {}, connected: true }) : Response.json({ personal: { connected: true, tools: [] } });
      case "/api/mcp/oauth-apps": return Response.json({ saved: [], redirect_uri: "" });
      case "/api/skills/plugins":
      case "/api/skills/sources": return Response.json([]);
      default: return Response.json({ error: "unexpected request" }, { status: 404 });
    }
  });
});

afterEach(() => {
  act(() => root.unmount());
  box.remove();
  vi.unstubAllGlobals();
  setLocale("en");
});

const buttons = (name: string) => [...box.querySelectorAll("button")].filter((b) =>
  (b.getAttribute("aria-label") ?? b.textContent?.trim()) === name);
const press = (name: string, index = 0) => act(async () => buttons(name)[index].click());

it.each(["Options for toolkit", "Options for personal", "Add"])("closes only the %s menu on Escape", async (name) => {
  await render();
  if (name === "Add") await press("Find and add more plugins");
  const trigger = buttons(name)[0];
  await press(name);
  const item = box.querySelector<HTMLButtonElement>('[role="menuitem"]')!;
  item.focus();
  const onEscape = vi.fn();
  window.addEventListener("keydown", onEscape);
  try {
    const escape = () => new KeyboardEvent("keydown", { key: "Escape", bubbles: true });
    await act(async () => { item.dispatchEvent(escape()); });
    expect(onEscape).not.toHaveBeenCalled();
    expect(box.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
    trigger.dispatchEvent(escape());
    expect(onEscape).toHaveBeenCalledOnce();
  } finally {
    window.removeEventListener("keydown", onEscape);
  }
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("dismisses the menu on focus leaving and keeps the list as a direct connector's return target", async () => {
  await render("connectors");
  await press("Options for personal");
  const row = buttons("Open personal")[0];
  await act(async () => row.focus());
  expect(box.querySelector('[role="menu"]')).toBeNull();
  expect(document.activeElement).toBe(row);
  await press("Open personal");
  await press("Your plugins");
  expect(buttons("Open personal")).toHaveLength(1);
});

it("does not suggest connector setup for a hooks-only plugin", async () => {
  await render();
  await press("Open events");
  expect(box.textContent).not.toContain("Connectors require");
  expect(box.textContent).toContain("Coscribe can’t run these components yet");
  setLocale("zh-CN");
  await render();
  expect(box.textContent).not.toContain("连接器需单独配置");
  expect(box.textContent).toContain("Coscribe 暂不支持运行这些组件");
});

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
  for (const name of componentNames.slice(0, 5)) expect(box.textContent).toContain(name);
  expect(box.textContent).toContain("Not supported yet");
  await press("Files");
  expect(box.textContent).toContain("license text");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("uses a qualified name for both files and switches without selecting a winner", async () => {
  await render("skills");
  expect(buttons("Open a:shared")).toHaveLength(1);
  await press("Open b:shared");
  expect(requests.filter((r) => r.path.includes("b%3Ashared/")).map((r) => r.path)).toEqual([
    "/api/skills/b%3Ashared/files?source_id=b", "/api/skills/b%3Ashared/files/SKILL.md?source_id=b",
  ]);
  await act(async () => box.querySelector<HTMLButtonElement>('[role="switch"]')!.click());
  expect(requests.filter((r) => r.method !== "GET")).toEqual([
    { method: "POST", path: "/api/skills/b%3Ashared/enabled?source_id=b", body: { enabled: true } },
  ]);
});

it("keeps the browser visible and links to site permissions without a tool switch", async () => {
  await render("connectors");
  await press("Open Browser");
  expect(box.querySelector('[role="switch"]')).toBeNull();
  await press("Permissions");
  expect(box.textContent).toContain("Workspace settings");
  setLocale("zh-CN");
  await render();
  expect(box.textContent).toContain("工作区设置");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("opens the existing connector from a connector-only package and returns to that package", async () => {
  await render();
  await press("Open declarations");
  expect(box.textContent).toContain("Connectors require separate setup");
  await act(async () => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith("crm"))!.click());
  await press("Tool permissions");
  expect(buttons("declarations")).toHaveLength(1);
  await press("declarations");
  expect(box.querySelector("h2")?.textContent).toBe("declarations");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("opens an unmatched declaration without connecting, signing in or showing another server's tools", async () => {
  await render();
  await press("Open toolkit");
  await act(async () => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith("mail"))!.click());
  expect(box.querySelector("h2")?.textContent).toBe("mail");
  expect(buttons("Add custom connector")).toHaveLength(1);
  expect(buttons("Tool permissions")).toHaveLength(0);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("keeps the market behind the settings link with a shared filter for skills and connectors", async () => {
  await render();
  expect(buttons("Add")).toHaveLength(0);
  await press("Find and add more plugins");
  expect(box.textContent).toContain("Popular plugins");
  expect(box.textContent).toContain("Hosted service");
  expect(buttons("Open Browser")).toHaveLength(1);
  await press("Skills");
  expect(box.textContent).not.toContain("Hosted service");
  expect(buttons("Open Browser")).toHaveLength(0);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("uses the panel preference in desktop settings and never sends a permission payload", async () => {
  const preference = vi.fn(async (enabled?: boolean) => enabled ?? true);
  vi.stubGlobal("coscribeDesktop", { openLinksInBuiltIn: preference });
  await act(async () => root.render(<BrowserTab active={false} onOpenWorkspaces={vi.fn()} />));
  await press("Open links in built-in browser");
  expect(preference.mock.calls).toEqual([[], [false]]);
  expect(box.querySelector('[role="switch"]')?.getAttribute("aria-checked")).toBe("false");
});

it("opens the connector catalog page directly from the chat deep link without connecting", async () => {
  await render("connectors", "provider");
  expect(box.querySelector("h2")?.textContent).toBe("Service");
  expect(buttons("Connect")).toHaveLength(1);
  await press("Plugin marketplace");
  expect(box.textContent).toContain("Popular plugins");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("waits for the package declarations before offering to open a mixed plugin", async () => {
  const original = globalThis.fetch;
  let release!: (result: Response) => void;
  const pending = new Promise<Response>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) =>
    path === "/api/skills/packages" ? pending : original(path, init));
  await render();
  expect(buttons("Open Browser")).toHaveLength(1);
  expect(buttons("Open b:shared")).toHaveLength(1);
  expect(buttons("Open toolkit")).toHaveLength(0);
  await act(async () => release(Response.json([kit])));
  await press("Open toolkit");
  expect(box.textContent).toContain("reviewer");
});

const pressComponent = (name: string) =>
  act(async () => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith(name))!.click());

async function openService(name: string) {
  await render();
  await press("Open declarations");
  await pressComponent(name);
}

it("offers the declared URL again after disconnecting without closing Settings", async () => {
  const original = globalThis.fetch;
  let connected = true;
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/mcp/servers/personal" && init?.method === "DELETE") {
      connected = false;
      return Response.json({});
    }
    if (path === "/api/mcp/servers" && !connected && (init?.method ?? "GET") === "GET") return Response.json({});
    if (path === "/api/skills/packages") {
      return Response.json([{ ...kit, name: "declarations", source_id: "declarations", components: [
        { kind: "connector", name: "remote", path: ".mcp.json", ...(connected ? { server: "personal" } : { setup: true }) },
      ] }]);
    }
    return original(path, init);
  });
  await openService("remote");
  await press("Disconnect");
  await pressComponent("remote");
  const fields = document.querySelectorAll<HTMLInputElement>('[role="dialog"] input');
  expect([...fields].map((field) => field.value)).toEqual(["remote", "https://custom.example/mcp"]);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("opens the matched catalog page for a service declared with another name", async () => {
  await openService("notes");
  expect(box.querySelector("h2")?.textContent).toBe("Service");
  expect(buttons("Connect")).toHaveLength(1);
  expect(buttons("declarations")).toHaveLength(1);
  await press("declarations");
  expect(box.querySelector("h2")?.textContent).toBe("declarations");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it.each([
  ["remote", ["remote", "https://custom.example/mcp"]],
  ["runner", ["runner", "demo", '["--dir","My Files"]']],
] as const)("prefills %s for confirmation without starting a service", async (name, values) => {
  await openService(name);
  const dialog = document.querySelector('[role="dialog"]');
  expect(dialog).toBeTruthy();
  expect([...dialog!.querySelectorAll("input")].map((field) => field.value)).toEqual(values);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("preserves an argument with spaces when the user confirms the local service", async () => {
  await openService("runner");
  const confirm = [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')]
    .find((button) => button.textContent === "Continue");
  await act(async () => confirm!.click());
  expect(requests.filter((r) => r.method !== "GET")).toEqual([{
    method: "POST", path: "/api/mcp/servers",
    body: { name: "runner", command: "demo", args: ["--dir", "My Files"], env: {} },
  }]);
});
