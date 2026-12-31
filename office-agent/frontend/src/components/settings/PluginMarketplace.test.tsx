// @vitest-environment jsdom
import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PluginsTab } from "./PluginsTab";

const box = document.createElement("div");
let root: ReturnType<typeof createRoot>;
const requests: { method: string; path: string }[] = [];
let data: Record<string, unknown>;
const withPluginData = (overrides: Record<string, unknown>) => Object.assign(data, overrides);
const render = () => act(async () => root.render(
  <StrictMode>
    <PluginsTab initialFilter="all" start={null} onCreateSkill={vi.fn()} onOpenBrowser={vi.fn()} onOpenWorkspaces={vi.fn()} />
  </StrictMode>
));
const buttons = (name: string) => [...box.querySelectorAll("button")].filter((b) =>
  (b.getAttribute("aria-label") ?? b.textContent?.trim()) === name);
const press = (name: string) => act(async () => buttons(name)[0].click());
const choose = async (option: string) => { await press("Filter plugins"); await press(option); };

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  document.body.append(box);
  root = createRoot(box);
  requests.length = 0;
  data = {
    "/api/mcp/catalog": [{ name: "provider", title: "Service", description: "Example", server_url: "https://example.org" }],
    "/api/mcp/servers": {}, "/api/mcp/oauth-apps": { saved: [], redirect_uri: "" },
    "/api/skills": [], "/api/skills/builtins": [], "/api/skills/packages": [],
    "/api/skills/plugins": [], "/api/skills/sources": [], "/api/tools": { tools: [] },
  };
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    requests.push({ path, method: init?.method ?? "GET" });
    return path in data ? Response.json(data[path]) : Response.json({ error: "Unavailable" }, { status: 404 });
  });
});

afterEach(() => {
  act(() => root.unmount());
  box.removeAttribute("data-settings-scroll");
  box.remove();
  vi.unstubAllGlobals();
});

const listSearch = () => box.querySelector<HTMLInputElement>('input[type="search"]')!;
async function searchFor(value: string) {
  const field = listSearch();
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

function showSection(title: string) {
  const section = [...box.querySelectorAll("section")].find((element) => element.querySelector("h3")?.textContent === title);
  const show = buttons("Show all").find((button) => section?.contains(button))!;
  return act(async () => show.click());
}

const services = Array.from({ length: 16 }, (_, i) => ({
  name: `service-${i}`, title: `Service ${i}`, description: "A hosted connector", server_url: `https://service-${i}.example/mcp`,
}));

it("opens all popular results on their own wide page and goes back to the same connector and search", async () => {
  withPluginData({ "/api/mcp/catalog": services });
  await render();
  await press("Find and add more plugins");
  await press("Connectors");
  await choose("Verified");
  await showSection("Popular plugins");
  expect(box.querySelector("h2")?.textContent).toBe("Popular plugins");
  expect(box.textContent).not.toContain("Show less");
  await searchFor("Service 15");
  await press("Open Service 15");
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Service 15");
  await press("Popular plugins");
  expect(listSearch().value).toBe("Service 15");
  expect(document.activeElement).toBe(buttons("Open Service 15")[0]);
  expect(buttons("Clear filter: Verified")).toHaveLength(1);
  expect(buttons("Connectors")[0].getAttribute("aria-pressed")).toBe("true");
  await press("Plugins");
  expect(listSearch().value).toBe("");
  expect(buttons("Open Service 15")).toHaveLength(0);
  expect(buttons("Clear filter: Verified")).toHaveLength(1);
  expect(document.activeElement).toBe(buttons("Show all")[0]);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("previews four installed items and keeps Your plugins, its filters and nested details in the marketplace", async () => {
  const skills = Array.from({ length: 5 }, (_, i) => ({
    source_id: "note-" + i, origin: "local", source: "custom", enabled: true, name: "Note " + i,
    description: "A local note", plugin: null, plugin_info: null, updated: "2026-12-10",
  }));
  withPluginData({ "/api/skills": [...skills, { ...skills[0], name: "Bundled", source: "builtin", origin: "builtin" }] });
  await render();
  await press("Find and add more plugins");
  await press("Skills");
  expect(buttons("Open Note 3")).toHaveLength(1);
  expect(buttons("Open Note 4")).toHaveLength(0);
  expect(box.textContent).toContain("Note 4");
  expect(box.textContent).not.toContain("Bundled");
  await showSection("Your plugins");
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Your plugins");
  expect(box.textContent).not.toContain("Popular plugins");
  expect(box.textContent).toContain("Bundled");
  await choose("Created by you");
  await press("Open Note 4");
  expect(box.querySelector("[data-plugin-market]")).not.toBeNull();
  await press("Your plugins");
  expect(document.activeElement).toBe(buttons("Open Note 4")[0]);
  expect(buttons("Clear filter: Created by you")).toHaveLength(1);
  await press("Plugins");
  expect(buttons("Clear filter: Created by you")).toHaveLength(0);
  expect(buttons("Skills")[0].getAttribute("aria-pressed")).toBe("true");
  await press("Your plugins");
  expect(box.querySelector("[data-plugin-market]")).toBeNull();
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it.each([
  [{ command: "local-service" }, "Local dev", "Local MCP server"],
  [{ server_url: "https://another.example/mcp" }, "Custom", "Custom connector"],
])("keeps a namesake service's actual source in the installed list and detail (%j)", async (server, origin, type) => {
  withPluginData({ "/api/mcp/servers": { provider: { ...server, connected: true, tools: [] } } });
  await render();
  const row = buttons("Open Service")[0];
  expect(row.textContent).toContain(type);
  expect(row.textContent).not.toContain("Official");
  await press("Open Service");
  expect(box.textContent).toContain(origin);
  expect(box.textContent).not.toContain("Official");
  expect(box.textContent).not.toContain("Example");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it.each([
  { server_url: "https://other.example/mcp", connected: true },
  { server_url: "https://example.org/other", connected: false, signin: { url: "https://other.example/login" } },
  { command: "local-service", connected: false },
])("keeps the catalog read-only when a different service has its name (%j)", async (server) => {
  withPluginData({ "/api/mcp/servers": { provider: server } });
  await render();
  await press("Find and add more plugins");
  const card = box.querySelector<HTMLElement>('[data-plugin-key="catalog:provider"]')!;
  expect(card.textContent).toContain("Name in use");
  expect(card.querySelector('[aria-label="Added"], [data-plugin-secondary]')).toBeNull();
  await act(async () => card.querySelector("button")!.click());
  expect(box.textContent).toContain("Example");
  expect(box.textContent).toContain("A different connector already uses the name");
  expect(box.querySelector('a[href="https://other.example/login"]')).toBeNull();
  for (const action of ["Manage", "Connect", "Reconnect", "Remove connector"]) expect(buttons(action)).toHaveLength(0);
  await press("Plugin marketplace");
  await press("Your plugins");
  await press("Open Service");
  expect(buttons("Remove connector")).toHaveLength(1);
  expect(box.textContent).not.toContain("Official");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("checks the command and arguments before showing a local catalog entry as added", async () => {
  const command = { command: "example", args: ["--folder", "My Files"] };
  const entries = ["same", "other"].map((name) => ({ name, ...command, description: "Local" }));
  withPluginData({
    "/api/mcp/catalog": entries,
    "/api/mcp/servers": { same: { ...command, connected: true }, other: { ...command, args: ["--folder", "My", "Files"], connected: true } },
  });
  await render();
  await press("Find and add more plugins");
  expect(box.querySelector('[data-plugin-key="catalog:same"] [aria-label="Added"]')).not.toBeNull();
  expect(box.querySelector('[data-plugin-key="catalog:other"]')?.textContent).toContain("Name in use");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("returns to quick add after previewing required setup without starting the service", async () => {
  const setup = { group: "example", provider: "Example", needs_secret: false, steps: [] };
  withPluginData({ "/api/mcp/catalog": [{ ...services[0], setup }] });
  await render();
  await press("Find and add more plugins");
  await press("Add Service 0");
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Service 0");
  await press("Plugin marketplace");
  expect(document.activeElement).toBe(buttons("Add Service 0")[0]);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("starts a new search or filter at the first result and preserves the position on Back", async () => {
  box.setAttribute("data-settings-scroll", "");
  withPluginData({ "/api/mcp/catalog": services });
  await render();
  await press("Find and add more plugins");
  await showSection("Popular plugins");
  box.scrollTop = 500;
  await press("Open Service 15");
  expect(box.scrollTop).toBe(0);
  await press("Popular plugins");
  expect(box.scrollTop).toBe(500);
  await searchFor("Service");
  expect(box.scrollTop).toBe(0);
  box.scrollTop = 400;
  await press("Connectors");
  expect(box.scrollTop).toBe(0);
});

it("keeps the marketplace width when managing an added service or opening a package, including a failed preview", async () => {
  const plugin = { id: "catalog", title: "Handbook", description: "Reference", skills: ["sample"], source: null, added: 0 };
  withPluginData({ "/api/skills/plugins": [plugin], "/api/mcp/servers": { provider: { server_url: "https://example.org", connected: true, tools: [] } } });
  await render();
  await press("Find and add more plugins");
  const catalog = [...box.querySelectorAll("section")].find((s) => s.textContent?.includes("Popular plugins"))!;
  await act(async () => catalog.querySelector<HTMLElement>('[aria-label="Open Service"]')!.click());
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Service");
  await press("Manage");
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Service");
  await press("Plugin marketplace");
  const card = [...box.querySelectorAll("button")].find((button) => button.textContent?.includes("Handbook"))!;
  await act(async () => card.click());
  expect(box.querySelector("[data-plugin-market] [role=alert]")).not.toBeNull();
  await press("Plugin marketplace");
  expect(document.activeElement?.textContent).toContain("Handbook");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("offers source management separately from adding a source and preserves the search on return", async () => {
  withPluginData({ "/api/skills/sources": [{ repo: "demo/source", plugins: 2, elsewhere: 0 }] });
  await render();
  await press("Find and add more plugins");
  await searchFor("weekly");
  await press("Add");
  expect([...box.querySelectorAll('[role="menuitem"]')].map((button) => button.textContent?.trim())).toEqual([
    "Upload a plugin or skill", "Add custom connector", "Create with Coscribe", "Add a source", "Manage sources",
  ]);
  await press("Manage sources");
  expect(box.querySelector("[data-plugin-market] h2")?.textContent).toBe("Manage sources");
  expect(box.textContent).toContain("demo/source");
  expect(box.textContent).toContain("installed plugins");
  expect(buttons("Remove source")).toHaveLength(1);
  await press("Plugin marketplace");
  expect(listSearch().value).toBe("weekly");
  expect(document.activeElement).toBe(buttons("Add")[0]);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("supports keyboard navigation in Add and returns focus without selecting an action", async () => {
  await render();
  await press("Find and add more plugins");
  await press("Add");
  const pressKey = (key: string) => act(async () => {
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  });
  expect(document.activeElement).toBe(buttons("Upload a plugin or skill")[0]);
  await pressKey("ArrowUp");
  expect(document.activeElement).toBe(buttons("Manage sources")[0]);
  await pressKey("Home");
  await pressKey("ArrowDown");
  expect(document.activeElement).toBe(buttons("Add custom connector")[0]);
  await pressKey("Escape");
  expect(document.activeElement).toBe(buttons("Add")[0]);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("keeps both marketplace filters available in the full directory and limits Community to added sources", async () => {
  const remote = { title: "Remote kit", id: "other", source: "demo/list", components: [], skills: ["sample"], description: "Example" };
  withPluginData({
    "/api/mcp/catalog": services,
    "/api/skills/sources": [{ repo: "demo/list", plugins: 1, elsewhere: 0 }],
    "/api/skills/plugins": [remote],
  });
  await render();
  await press("Find and add more plugins");
  await showSection("Popular plugins");
  expect(box.textContent).not.toContain("Remote kit");
  await choose("Community");
  expect(box.textContent).toContain("Remote kit");
  expect(buttons("Open Service 0")).toHaveLength(0);
  await choose("Verified");
  expect(box.textContent).not.toContain("Remote kit");
  expect(buttons("Open Service 0")).toHaveLength(1);
  await press("Plugins");
  expect(box.textContent).toContain("Remote kit");
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("refreshes the cached community list after a pending source is pinned", async () => {
  const plugin = { id: "team", title: "Team notes", source: "demo/list", description: "Sample", repo: "team/notes" };
  const resolved = { ...plugin, skills: ["notes"], files: [], skill_details: [], added: 0 };
  withPluginData({
    "/api/skills/sources": [{ repo: "demo/list", plugins: 1, elsewhere: 0 }],
    "/api/skills/plugins": [{ ...plugin, skills: [], status: "pending" }],
    "/api/skills/plugins/team": { status: "pending" },
    "/api/skills/plugins/team/resolve": resolved,
  });
  await render();
  await press("Find and add more plugins");
  await choose("Community");
  const card = () => [...box.querySelectorAll("button")].find((b) => b.textContent?.startsWith("Team notes"))!;
  expect(card().textContent).toContain("External repository");
  expect(card().textContent).not.toContain("Not supported yet");
  withPluginData({ "/api/skills/plugins": [resolved] });
  await act(async () => card().click());
  await press("Plugin marketplace");
  expect(card().textContent).toContain("Skills");
  expect(document.activeElement).toBe(card());
  expect(requests.filter((r) => r.method !== "GET")).toEqual([{ method: "POST", path: "/api/skills/plugins/team/resolve" }]);
});

it("keeps a failed removal visible and reloads the source index only after successful removal", async () => {
  const source = "demo/list";
  const path = "/api/skills/sources/" + source;
  withPluginData({
    "/api/skills/sources": [{ repo: source, plugins: 1, elsewhere: 0 }],
    "/api/skills": [{ name: "handbook", source: "github", source_repo: source, enabled: true, description: "Notes" }],
  });
  await render();
  await press("Find and add more plugins");
  await press("Add");
  await press("Manage sources");
  await press("Remove source");
  expect(box.querySelector("[role=alert]")?.textContent).toContain("Unavailable");
  expect(box.textContent).toContain(source);
  withPluginData({ [path]: { removed: source }, "/api/skills/sources": [] });
  await press("Remove source");
  expect(box.textContent).toContain("No sources yet");
  await press("Plugin marketplace");
  expect(buttons("Remove source")).toHaveLength(0);
  expect(buttons("Open handbook")).toHaveLength(1);
  expect(requests.filter((r) => r.method !== "GET")).toEqual([{ method: "DELETE", path }, { method: "DELETE", path }]);
});
