// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { clearBrowsingData } from "../../lib/electron";
import { setLocale } from "../../lib/i18n";
import { BrowserTab } from "./BrowserTab";

vi.mock(import("../../lib/electron"), async (importOriginal) => ({
  ...await importOriginal(),
  canClearBrowsingData: () => true,
  clearBrowsingData: vi.fn(),
}));

it("shows only live chat grants, revokes one site in one chat and leaves the workspace link in place", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let grants = [
    { threadId: "a", host: "example.com" },
    { threadId: "b", host: "example.com" },
    { threadId: "b", host: "example.org" },
  ];
  const revoke = vi.fn(async (id: string, host: string) => {
    grants = grants.filter((g) => g.threadId !== id || g.host !== host);
  });
  vi.stubGlobal("coscribeDesktop", { getChatSiteGrants: async () => grants, revokeChatSiteGrant: revoke });
  vi.stubGlobal("fetch", async (path: string) => {
    if (path === "/api/threads") return Response.json([{ thread_id: "a", preview: "Budget" }, { thread_id: "b", preview: "Invoices" }]);
    if (path === "/api/secrets") return Response.json({ keychain: true, secrets: [] });
    throw new Error(path);
  });
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = () => root.render(<BrowserTab active onOpenWorkspaces={vi.fn()} />);
  const rows = () => [...container.querySelectorAll("li")];
  const press = (index: number) => act(async () => rows()[index].querySelector("button")!.click());
  try {
    setLocale("en");
    await act(async () => render());
    expect(container.textContent).toContain("Allowed for this chat");
    expect(container.textContent).toContain("this device");
    expect(container.textContent?.match(/Open Workspaces/g)).toHaveLength(1);
    expect(rows()).toHaveLength(3);
    expect(rows()[0].textContent).toContain("Budget");
    expect(rows()[1].textContent).toContain("Invoices");
    expect(rows()[0].querySelector("button")?.textContent).toBe("Revoke");
    revoke.mockRejectedValueOnce(new Error("unavailable"));
    await press(1);
    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(rows()).toHaveLength(3);
    await press(1);
    expect(revoke).toHaveBeenLastCalledWith("b", "example.com");
    expect(rows()).toHaveLength(2);
    expect(rows()[0].textContent).toContain("example.com");
    expect(rows()[1].textContent).toContain("example.org");
    setLocale("zh-CN");
    await act(async () => render());
    expect(container.textContent).toContain("本次对话允许");
    expect(rows()[0].querySelector("button")?.textContent).toBe("撤回");
    await press(0);
    await press(0);
    expect(container.textContent).not.toContain("本次对话允许");
    expect(container.textContent).toContain("打开工作区设置");
    expect(container.textContent).toContain("这台设备");
  } finally {
    act(() => root.unmount());
    setLocale("en");
    vi.unstubAllGlobals();
  }
});

it("distinguishes chats with identical titles and keeps an unlisted chat revocable", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const revoke = vi.fn();
  vi.stubGlobal("coscribeDesktop", {
    getChatSiteGrants: async () => ["alpha", "beta", "missing"].map((threadId) => ({ threadId, host: "example.org" })),
    revokeChatSiteGrant: revoke,
  });
  vi.stubGlobal("fetch", async (path: string) => Response.json(path === "/api/secrets"
    ? { keychain: true, secrets: [] }
    : ["alpha", "beta"].map((thread_id) => ({ thread_id, preview: "Report" }))));
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(<BrowserTab active onOpenWorkspaces={vi.fn()} />));
    const rows = [...container.querySelectorAll("li")];
    expect(rows[0].textContent).toContain("Report · alpha");
    expect(rows[1].textContent).toContain("Report · beta");
    expect(rows[2].textContent).toContain("missing");
    await act(async () => rows[2].querySelector("button")!.click());
    expect(revoke).toHaveBeenCalledWith("missing", "example.org");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("translates the clear confirmation when the mounted browser settings change language", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const clear = vi.mocked(clearBrowsingData);
  clear.mockResolvedValueOnce(true).mockResolvedValueOnce(false);
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = () => root.render(<BrowserTab active={false} onOpenWorkspaces={() => {}} />);
  const button = (label: string) => [...container.querySelectorAll("button")].find((el) => el.textContent === label)!;
  try {
    setLocale("en");
    await act(async () => render());
    await act(async () => button("Clear browsing data").click());
    expect(container.textContent).toContain("Cleared.");
    setLocale("zh-CN");
    await act(async () => render());
    expect(button("清除浏览数据")).toBeDefined();
    expect(container.textContent).toContain("已清除。");
    expect(container.textContent).not.toContain("Cleared.");
    setLocale("en");
    await act(async () => render());
    expect(container.textContent).toContain("Cleared.");
    expect(container.textContent).not.toContain("已清除。");
    expect(clear).toHaveBeenCalledTimes(1);
    await act(async () => button("Clear browsing data").click());
    expect(clear).toHaveBeenCalledTimes(2);
    expect(container.textContent).not.toContain("Cleared.");
  } finally {
    act(() => root.unmount());
    setLocale("en");
    clear.mockReset();
    vi.unstubAllGlobals();
  }
});

it("groups the login controls, keeps authorization instructions and preserves editing and deletion", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const login = { name: "LOGIN_OA_EXAMPLE_COM", hosts: ["oa.example.com"], username: "example-user", created_at: null };
  let secrets = [login, { name: "REQUEST_KEY", hosts: ["example.com"], username: "", created_at: null }];
  const writes: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (path === "/api/secrets") return Response.json({ keychain: true, secrets });
    const method = init!.method!;
    writes.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (method === "DELETE") secrets = secrets.filter((item) => item.name !== login.name);
    return Response.json(method === "DELETE" ? { deleted: login.name } : login);
  });
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  const workspaces = vi.fn();
  const render = () => root.render(<BrowserTab active onOpenWorkspaces={workspaces} />);
  const button = (label: string, scope: ParentNode = container) => [...scope.querySelectorAll("button")].find((el) => el.textContent?.trim() === label)!;
  try {
    setLocale("en");
    await act(async () => render());
    const group = container.querySelector('[data-setting-label="Saved logins"]')!;
    expect(container.textContent).not.toContain("Allowed for this chat");
    const browsing = container.querySelector('[data-setting-label="Browsing data"]')!;
    expect(group.textContent).toContain("Login information");
    expect(group.textContent).toContain("HTTPS page");
    expect(group.textContent).toContain("Edit workspace > Secrets");
    expect(group.textContent).not.toContain("REQUEST_KEY");
    expect(group.contains(button("Add login"))).toBe(true);
    expect(browsing.contains(button("Clear browsing data"))).toBe(true);
    await act(async () => button("Open Workspaces").click());
    expect(workspaces).toHaveBeenCalledOnce();
    await act(async () => button("Add login").click());
    const form = group.querySelector('[aria-label="Add a login"]')!;
    expect(form.querySelectorAll("input")).toHaveLength(3);
    expect(button("Save", form).disabled).toBe(true);
    expect(form.querySelector('input[type="password"]')?.getAttribute("autocomplete")).toBe("new-password");
    await act(async () => button("Cancel", form).click());
    expect(group.querySelector('[aria-label="Add a login"]')).toBeNull();
    expect(writes).toEqual([]);
    await act(async () => button("Change").click());
    const edit = group.querySelector('[aria-label="Change the login for oa.example.com"]')!;
    expect(edit.querySelector("input")?.value).toBe(login.username);
    expect(edit.querySelector<HTMLInputElement>('input[type="password"]')?.value).toBe("");
    await act(async () => button("Save", edit).click());
    expect(writes).toEqual([{ method: "PUT", path: `/api/secrets/${login.name}`, body: { hosts: login.hosts, username: login.username } }]);
    await act(async () => button("Delete").click());
    await act(async () => button("Cancel", document.querySelector('[role="dialog"]')!).click());
    expect(writes).toHaveLength(1);
    await act(async () => button("Delete").click());
    await act(async () => button("Delete", document.querySelector('[role="dialog"]')!).click());
    expect(writes[1]).toEqual({ method: "DELETE", path: `/api/secrets/${login.name}`, body: undefined });
    expect(group.textContent).toContain("No saved logins yet");
    setLocale("zh-CN");
    await act(async () => render());
    expect(container.textContent).toContain("安全与授权");
    expect(container.textContent).toContain("添加后，助手可以在授权的情况下登录网站。");
    expect(container.textContent).toContain("浏览数据");
    expect(container.textContent).not.toContain("Login information");
  } finally {
    act(() => root.unmount());
    container.remove();
    setLocale("en");
    vi.unstubAllGlobals();
  }
});
