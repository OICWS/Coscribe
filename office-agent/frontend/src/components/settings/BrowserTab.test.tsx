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
