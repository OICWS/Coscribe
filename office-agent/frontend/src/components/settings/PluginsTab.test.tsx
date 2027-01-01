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
  // jsdom has no modal methods. Keep the stand-ins on this test's dialogs.
  const create = document.createElement.bind(document);
  vi.spyOn(document, "createElement").mockImplementation((tag, options) => {
    const element = create(tag, options);
    if (element instanceof HTMLDialogElement) {
      element.showModal = () => { element.open = true; };
      element.close = () => { element.open = false; };
    }
    return element;
  });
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
  vi.restoreAllMocks();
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
  expect(buttons("Remove connector")).toHaveLength(0);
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

const removalPrompt = () => document.querySelector<HTMLDialogElement>("dialog[open]")!;
const answerRemoval = (label: string) => act(async () => {
  [...removalPrompt().querySelectorAll("button")].find((button) => button.textContent === label)!.click();
});

it("explains connector removal from the row menu and sends nothing on Escape or Cancel", async () => {
  await render("connectors");
  for (const dismiss of ["Escape", "Cancel"]) {
    await press("Options for personal");
    expect(buttons("Refresh tools list")).toHaveLength(1);
    expect(buttons("Disconnect")).toHaveLength(0);
    await press("Remove connector");
    const prompt = removalPrompt();
    expect(prompt.querySelector("h2")?.textContent).toBe("Remove connector?");
    expect(prompt.textContent).toContain("personal");
    expect(prompt.textContent).toContain("connection settings");
    expect(prompt.textContent).toContain("tool permissions");
    expect(prompt.textContent).toContain("sign-in");
    expect(document.activeElement?.textContent).toBe("Cancel");
    if (dismiss === "Escape") {
      const escape = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
      await act(async () => { document.activeElement!.dispatchEvent(escape); });
      expect(escape.defaultPrevented).toBe(true);
    } else await answerRemoval("Cancel");
    expect(removalPrompt()).toBeNull();
    expect(buttons("Open personal")).toHaveLength(1);
    expect(requests.every((r) => r.method === "GET")).toBe(true);
  }
});

it.each([
  { connected: true },
  { connected: false },
  { connected: false, signin: { url: "https://example.com/login" } },
])("confirms removal on the marketplace page, including during sign-in (%j)", async (info) => {
  const server_url = "https://example.com/private";
  withPluginData({
    "/api/mcp/catalog": [{ name: "provider", title: "Service", description: "Hosted service", server_url }],
    "/api/mcp/servers": { provider: { ...info, server_url } },
  });
  await render("connectors", "provider");
  expect(buttons("Cancel")).toHaveLength(0);
  await press("Remove connector");
  expect(removalPrompt().textContent).toContain("Service");
  expect(removalPrompt().textContent).toContain("provider");
  expect(removalPrompt().textContent).toContain("example.com");
  expect(removalPrompt().textContent).not.toContain("/private");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
  await answerRemoval("Remove");
  expect(requests.filter((r) => r.method !== "GET")).toEqual([
    { method: "DELETE", path: "/api/mcp/servers/provider", body: undefined },
  ]);
  // A rejected DELETE must leave the original connector actions available.
  expect(box.textContent).toContain("Couldn’t remove");
  expect(buttons("Remove connector")).toHaveLength(1);
  if ("signin" in info) expect(box.querySelector('a[href="https://example.com/login"]')).not.toBeNull();
});

it("does not apply an old confirmation to a connector replaced under the same name", async () => {
  const provider = { connected: true, server_url: "https://first.example/mcp" };
  withPluginData({ "/api/mcp/servers": { provider } });
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  try {
    await render("connectors");
    await press("Options for Service");
    await press("Remove connector");
    provider.server_url = "https://second.example/mcp";
    await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    expect(box.textContent).toContain("second.example");
    await answerRemoval("Remove");
    expect(requests.every((r) => r.method === "GET")).toBe(true);
    expect(box.textContent).toContain("changed");
    expect(buttons("Open Service")).toHaveLength(1);
  } finally {
    vi.useRealTimers();
  }
});

it("offers the declared URL again after confirmed removal without closing Settings", async () => {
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
  await press("Remove connector");
  expect(connected).toBe(true);
  await answerRemoval("Remove");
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

// These fixtures deliberately share publisher strings, names and component types.
function withPluginData(responses: Record<string, unknown>) {
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) =>
    path in responses && !init?.method ? Promise.resolve(Response.json(responses[path])) : original(path, init));
}

const choose = async (option: string) => {
  await press("Filter plugins");
  await press(option);
};

it("offers just Created by you in Settings and lets Escape return focus without closing Settings", async () => {
  await render();
  await press("Filter plugins");
  const menu = box.querySelector('[role="menu"]')!;
  expect(menu.textContent).toBe("Created by you");
  expect(document.activeElement).toBe(buttons("Created by you")[0]);
  const escape = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  await act(async () => { document.activeElement!.dispatchEvent(escape); });
  expect(escape.defaultPrevented).toBe(true);
  expect(box.querySelector('[role="menu"]')).toBeNull();
  expect(document.activeElement).toBe(buttons("Filter plugins")[0]);
  expect(buttons("Sort by name")).toHaveLength(1);
});

it("finds local skills from /create-skill and Create with Coscribe without a save event, even after edits", async () => {
  const skills = ["weekly-report", "from-creator"].map((name) => ({
    ...sameName("user///" + name), name, conflict: false, enabled: true,
  }));
  withPluginData({ "/api/skills": skills });
  for (const updated of ["2026-12-14", "2026-12-29"]) {
    skills.forEach(skill => { skill.updated = updated; });
    await render("skills");
    await choose("Created by you");
    expect(buttons("Open weekly-report")).toHaveLength(1);
    expect(buttons("Open from-creator")).toHaveLength(1);
    expect(buttons("Open toolkit")).toHaveLength(0);
    await press("Options for from-creator");
    expect(box.querySelector('[role="menu"]')?.textContent).not.toMatch(/as mine/i);
    await act(async () => root.render(null));
  }
});

it("keeps a marked upload through edits but forgets it on removal before a same-folder upload", async () => {
  const upload: SkillInfo = { ...sameName("user///draft"), name: "draft", origin: "custom", conflict: false };
  const skills = [upload];
  withPluginData({ "/api/skills": skills });
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    if (path === "/api/skills/draft?source_id=user%2F%2F%2Fdraft" && init?.method === "DELETE") {
      skills.pop();
      return Promise.resolve(Response.json({ removed: "draft", skills: [] }));
    }
    return original(path, init);
  });
  await render();
  await press("Options for draft");
  await press("Mark as mine");
  await act(async () => root.render(null));
  upload.updated = "2026-12-29";
  await render();
  await choose("Created by you");
  expect(buttons("Open draft")).toHaveLength(1);
  await press("Options for draft");
  await press("Remove");
  const confirm = [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')]
    .find(button => button.textContent === "Remove");
  await act(async () => confirm!.click());
  expect(skills).toHaveLength(0);
  await act(async () => root.render(null));
  skills.push({ ...upload });
  await render();
  expect(buttons("Open draft")).toHaveLength(1);
  await choose("Created by you");
  expect(buttons("Open draft")).toHaveLength(0);
});

it("requires an explicit mark for uploads and distinguishes duplicate names", async () => {
  withPluginData({ "/api/skills": ["a", "b"].map(source => ({
    ...sameName(source), identity: source + ":shared", origin: "custom",
  })) });
  localStorage.clear();
  await render();
  await choose("Created by you");
  expect(buttons("Open Browser")).toHaveLength(0);
  expect(buttons("Open personal")).toHaveLength(0);
  expect(buttons("Open toolkit")).toHaveLength(0);
  expect(buttons("Open a:shared")).toHaveLength(0);
  await press("Clear filter: Created by you");
  await press("Options for b:shared");
  await press("Mark as mine");
  await choose("Created by you");
  expect(buttons("Open a:shared")).toHaveLength(0);
  expect(buttons("Open b:shared")).toHaveLength(1);
  await press("Connectors");
  expect(buttons("Open b:shared")).toHaveLength(0);
  await press("Skills");
  await press("Open b:shared");
  await press("Your plugins");
  expect(buttons("Open a:shared")).toHaveLength(0);
  await press("Options for b:shared");
  await press("Unmark as mine");
  expect(buttons("Open b:shared")).toHaveLength(0);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
  localStorage.clear();
});

it("combines the market filter with type, never promotes a third-party copy, and clears on tab changes", async () => {
  const pack = {
    skills: ["kit"], author: "Anthropic", repo: "anthropics/skills", commit: "a".repeat(40), description: "Example",
    components: [{ kind: "connector", name: "crm" }], added: 0, license: "MIT", updated: "", version: "",
  };
  withPluginData({
    "/api/skills/plugins": [
      { ...pack, title: "Directory kit", id: "kit", source: null },
      { ...pack, title: "Unchecked kit", id: "bad", source: null, status: "unverified" },
      { ...pack, title: "Other kit", id: "other", source: "demo/list", revision: "pinned" },
      { ...pack, title: "Only skill", id: "doc", source: "demo/list", components: [] },
    ],
    "/api/skills/sources": [{ repo: "demo/list", plugins: 2, elsewhere: 0 }],
  });
  await render();
  await choose("Created by you");
  await press("Find and add more plugins");
  await press("Filter plugins");
  expect(buttons("Created by you")).toHaveLength(0);
  expect(buttons("Community")).toHaveLength(1);
  await press("Verified");
  expect(box.textContent).toContain("does not endorse the publisher or guarantee the plugin’s safety");
  expect(box.textContent).toContain("Directory kit");
  expect(box.textContent).toContain("Hosted service");
  expect(box.textContent).not.toContain("Other kit");
  expect(box.textContent).not.toContain("Unchecked kit");
  expect(box.textContent).not.toContain("demo/list");
  expect(buttons("Open Browser")).toHaveLength(0);
  await choose("Community");
  expect(box.textContent).toContain("Other kit");
  expect(box.textContent).toContain("Only skill");
  expect(box.textContent).not.toContain("Hosted service");
  expect(box.textContent).not.toContain("Directory kit");
  await press("Connectors");
  expect(box.textContent).toContain("Other kit");
  expect(box.textContent).not.toContain("Only skill");
  await press("Filter plugins");
  expect(buttons("Community")[0].getAttribute("aria-checked")).toBe("true");
  await press("Community");
  expect(box.textContent).toContain("Directory kit");
  expect(box.textContent).toContain("Hosted service");
  await choose("Verified");
  await press("Your plugins");
  expect(buttons("Open Browser")).toHaveLength(1);
  expect(buttons("Open personal")).toHaveLength(1);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("does not label a namesake service with a different address as verified", async () => {
  withPluginData({ "/api/mcp/servers": { provider: { connected: true, server_url: "https://custom.example" } } });
  await render();
  await press("Find and add more plugins");
  await choose("Verified");
  expect(box.textContent).not.toContain("Hosted service");
});

it("keeps a mixed plugin active under Skills, with a separate setup action and collapsible included skills", async () => {
  const mixed = { ...kit, components: [{ kind: "connector", name: "notes", catalog: "provider" }, kit.components![2]] };
  withPluginData({
    "/api/skills/packages": [mixed],
    "/api/skills": [
      { ...sameName("mixed/summary"), name: "summary", plugin: kit.name, plugin_info: mixed, enabled: true },
      { ...sameName("builtin/weekly"), source: "builtin", origin: "builtin", name: "weekly", conflict: false, enabled: true },
    ],
  });
  await render("skills");
  expect(buttons("Open toolkit")).toHaveLength(1);
  expect(buttons("Open weekly")).toHaveLength(0);
  await press("Included · weekly");
  expect(buttons("Open weekly")).toHaveLength(1);
  await press("Included · weekly");
  expect(buttons("Open weekly")).toHaveLength(0);
  const setup = buttons("Finish setup for toolkit")[0];
  expect(setup.closest("section")?.querySelector("h3")?.textContent).toBe("Active");
  expect(setup.closest("button button")).toBeNull();
  await press("Connectors");
  expect(buttons("Finish setup for toolkit")).toHaveLength(1);
  await press("Finish setup for toolkit");
  expect(box.querySelector("h2")?.textContent).toBe("Service");
  expect(buttons("Connect")).toHaveLength(1);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("uses all live connections for mixed packages even when the connector row is filtered out", async () => {
  await render("skills");
  const section = buttons("Open toolkit")[0].closest("section")!;
  expect(section.querySelector("h3")?.textContent).toBe("Active");
  expect(section.textContent).toContain("Skills off");
  expect(buttons("Finish setup for toolkit")).toHaveLength(0);
  await press("Connectors");
  expect(buttons("Open declarations")[0].textContent).not.toContain("Declared only");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("keeps a catalog declaration separate when the connector list has a newer namesake", async () => {
  withPluginData({
    "/api/skills/packages": [{ ...kit, components: [{ kind: "connector", name: "crm", catalog: "provider" }] }],
    "/api/mcp/servers": { provider: { connected: true, server_url: "https://other.example" } },
  });
  await render("connectors");
  await press("Finish setup for toolkit");
  expect(box.textContent).toContain("Name in use");
  expect(buttons("Remove connector")).toHaveLength(0);
  await press("toolkit");
  await pressComponent("crm");
  expect(box.textContent).toContain("Name in use");
  expect(buttons("Remove connector")).toHaveLength(0);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("refreshes the package after a confirmed catalog connection and removes Finish setup", async () => {
  let connected = false;
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/skills/packages") return Response.json([{ ...kit, components: [
      { kind: "connector", name: "crm", ...(connected ? { server: "provider" } : { catalog: "provider" }) },
    ] }]);
    if (path === "/api/mcp/servers") {
      if (init?.method === "POST") connected = true;
      else if (connected) return Response.json({ provider: { connected, server_url: "https://example.com", tools: [] } });
    }
    return original(path, init);
  });
  await render("skills");
  await press("Finish setup for toolkit");
  expect(connected).toBe(false);
  await press("Connect");
  await press("toolkit");
  await press("Your plugins");
  expect(buttons("Open toolkit")).toHaveLength(1);
  expect(buttons("Finish setup for toolkit")).toHaveLength(0);
  await press("All");
  await choose("Created by you");
  expect(buttons("Open Service")).toHaveLength(0);
});

it("lets the user choose the service if several parts still need setup", async () => {
  await render("connectors");
  await press("Finish setup for declarations");
  expect(box.querySelector("h2")?.textContent).toBe("declarations");
  expect(box.textContent).toContain("runner");
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("remembers only an accepted manual connector, clearing the mark on removal", async () => {
  const original = globalThis.fetch;
  let added = false;
  let attempts = 0;
  let rejectRemoval!: (result: Response) => void;
  const pending = new Promise<Response>((resolve) => { rejectRemoval = resolve; });
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/mcp/servers/manual" && init?.method === "DELETE") {
      if (++attempts === 1) return pending;
      added = false;
      return Response.json({});
    }
    if (path === "/api/mcp/servers") {
      if (init?.method === "POST") added = true;
      else if (added) return Response.json({ manual: { connected: true, server_url: "https://example.org", tools: [] } });
    }
    return original(path, init);
  });
  await render();
  await press("Find and add more plugins");
  await press("Add");
  await press("Add custom connector");
  const dialog = document.querySelector('[role="dialog"]')!;
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  await act(async () => {
    dialog.querySelectorAll("input").forEach((field, i) => {
      setValue.call(field, i ? "https://example.org" : "manual");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
  });
  const confirm = [...dialog.querySelectorAll("button")].find((button) => button.textContent === "Continue");
  await act(async () => confirm!.click());
  expect(added).toBe(true);
  await press("Plugin marketplace");
  await press("Your plugins");
  await choose("Created by you");
  expect(buttons("Open manual")).toHaveLength(1);
  expect(localStorage.getItem("coscribe.createdPlugins")).not.toContain("example.org");
  await press("Options for manual");
  await press("Remove connector");
  await answerRemoval("Cancel");
  expect(attempts).toBe(0);
  await press("Options for manual");
  await press("Remove connector");
  await answerRemoval("Remove");
  expect(attempts).toBe(1);
  expect(box.textContent).toContain("Removing");
  expect(buttons("Options for manual")).toHaveLength(0);
  await act(async () => rejectRemoval(Response.json({}, { status: 503 })));
  expect(box.textContent).toContain("Couldn’t remove");
  expect(added).toBe(true);
  expect(localStorage.getItem("coscribe.createdPlugins")).toContain("manual");
  await press("Open manual");
  await press("Remove connector");
  await answerRemoval("Remove");
  expect(attempts).toBe(2);
  expect(added).toBe(false);
  expect(localStorage.getItem("coscribe.createdPlugins")).not.toContain("manual");
});

it("groups a saved connector awaiting sign-in before Active without treating a disabled skill as a login failure", async () => {
  withPluginData({ "/api/mcp/servers": { personal: { connected: false, tools: [], signin: { url: "https://example.org/" } } } });
  await render();
  const sections = [...box.querySelectorAll("section")];
  expect(sections.map((s) => s.querySelector("h3")?.textContent)).toEqual(["Needs attention", "Active", "Inactive"]);
  expect(sections[0].textContent).toContain("Waiting for sign-in");
  expect(sections[1].contains(buttons("Open Browser")[0])).toBe(true);
  expect(sections[2].contains(buttons("Open a:shared")[0])).toBe(true);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("keeps Included open after a visit and lets the user fold it even when it is the only group", async () => {
  withPluginData({
    "/api/skills": [{ ...sameName("builtin/sample"), name: "Sample", source: "builtin", enabled: true, conflict: false }],
    "/api/skills/packages": [],
  });
  await render("skills");
  expect(buttons("Open Sample")).toHaveLength(1);
  const fold = () => box.querySelector<HTMLButtonElement>("section button[aria-expanded]")!;
  expect(fold()?.getAttribute("aria-expanded")).toBe("true");
  await act(async () => fold().click());
  expect(buttons("Open Sample")).toHaveLength(0);
  await act(async () => fold().click());
  await press("All");
  await press("Open Sample");
  await press("Your plugins");
  expect(buttons("Open Sample")).toHaveLength(1);
  expect(document.activeElement).toBe(buttons("Open Sample")[0]);
});
