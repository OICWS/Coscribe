import { expect, test } from "@playwright/test";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { freshThreadPath, waitForConnected } from "./helpers";

// Only a real browser moves the focus with Tab and keeps the page behind a modal out of reach.
test("the Memory dock confirms discarding and keeps the confirmation modal", async ({ page }) => {
  await page.route("**/api/threads/*/memory", (route) =>
    route.fulfill({ json: { workspace: "e2e", revision: "r1", goal: "", writable: true, auto: false, files: [] } }),
  );
  await page.goto(freshThreadPath("workspace-memory"));
  await waitForConnected(page);
  const picker = page.getByTitle("Choose this conversation's workspace");
  await picker.click();
  await expect(page.getByRole("button", { name: "Memory", exact: true })).toHaveCount(1);
  await picker.click();
  await page.getByRole("button", { name: "Memory", exact: true }).click();
  const panel = page.getByRole("region", { name: "Memory", exact: true });
  const close = panel.getByRole("button", { name: "Close Memory" });
  const goal = panel.getByRole("textbox", { name: "Initial goal" });
  await expect(goal).toBeEditable();
  await goal.fill("Finish the report");
  const question = page.getByRole("dialog", { name: "Discard unsaved changes?" });
  await close.click();
  await expect(question.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(question.getByRole("button", { name: "Discard changes" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(question.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(question).toHaveCount(0);
  await expect(goal).toHaveValue("Finish the report");
  await page.getByRole("button", { name: "Memory", exact: true }).click();
  await expect(question).toBeVisible();
  await question.getByRole("button", { name: "Discard changes" }).click();
  await expect(panel).toHaveCount(0);
  await expect(picker).toBeVisible();
});

test("a rule's choices and its question open over the rule editor", async ({ page }) => {
  await page.route("**/api/threads/*/rules", (route) =>
    route.fulfill({ json: { workspace: "e2e", revision: "r1", editable: true, windows: false, rules: [] } }),
  );
  await page.goto(freshThreadPath("workspace-rules"));
  await waitForConnected(page);
  const picker = page.getByTitle("Choose this conversation's workspace");
  const name = (await picker.innerText()).trim();
  await picker.click();
  await expect(page.getByRole("button", { name: /^Rules$/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Edit " + name, exact: true }).click();
  await page.getByRole("button", { name: /^Rules / }).click();
  await page.getByRole("button", { name: "Add a rule" }).click();

  const editor = page.getByRole("dialog", { name: "Add a rule" });
  await expect(editor.getByRole("textbox", { name: "Description" })).toBeFocused();
  await editor.getByRole("button", { name: "Action", exact: true }).click();
  await page.getByRole("menuitemradio", { name: "Write a file" }).click();
  await expect(editor.getByRole("button", { name: "Action", exact: true })).toHaveText("Write a file");
  await editor.getByRole("textbox", { name: "Description" }).fill("Reports");

  const question = page.getByRole("dialog", { name: "Discard unsaved changes?" });
  for (let time = 0; time < 3; time += 1) {
    await page.keyboard.press("Escape");
    await expect(question.getByRole("button", { name: "Cancel" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(question).toHaveCount(0);
    await expect(editor.getByRole("textbox", { name: "Description" })).toHaveValue("Reports");
  }
  await page.keyboard.press("Escape");
  await question.getByRole("button", { name: "Discard changes" }).click();
  await expect(editor).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add a rule" })).toBeVisible();
});


// Use deterministic route responses for the successful-write UI ordering. The real service
// and persistence path are also covered separately below, never by this fixture.
test("a queued Context source waits for the saved draft before opening", async ({ page }) => {
  const alpha = { file: "alpha.md", revision: "a1", text: "Saved alpha", trusted: true };
  const ref = { file: "ref.md", revision: "r2", text: "Current reference", trusted: true };
  const files = [alpha, ref].map(file => ({ ...file, bytes: file.text.length, modified: "2026-05-01T01:01:01Z", description: file.file }));
  const operations: string[] = [];
  await page.route("**/api/threads/*/memory", route =>
    route.fulfill({ json: { workspace: "reference-e2e", revision: "s1", goal: "", writable: true, auto: false, files } }));
  await page.route(/\/memory\/files\/alpha\.md(?:\?|$)/, route => {
    if (route.request().method() === "PUT") {
      operations.push("PUT alpha");
      expect(route.request().postDataJSON()).toEqual({ workspace: "reference-e2e", expected_revision: "a1", text: "Edited alpha" });
      return route.fulfill({ json: { ...alpha, revision: "a2", text: "Edited alpha" } });
    }
    operations.push("GET alpha");
    return route.fulfill({ json: alpha });
  });
  await page.route(/\/memory\/files\/ref\.md(?:\?|$)/, route => {
    operations.push("GET ref");
    return route.fulfill({ json: ref });
  });
  await page.route("**/api/threads/*/context-breakdown", route => route.fulfill({ json: {
    context_window: 1000, total_tokens: 10, total_is_estimated: false,
    categories: [{ key: "memory_files", label: "Memory files", tokens: 10 }],
    groups: [{ key: "memory_files", deferred: false, items: [{ name: "ref.md", file: "ref.md", revision: "r1", tokens: 10 }] }],
  } }));
  await page.goto(freshThreadPath("memory-reference-save"));
  await waitForConnected(page);
  await page.getByRole("button", { name: "Memory", exact: true }).click();
  const panel = page.getByRole("region", { name: "Memory", exact: true });
  await panel.getByRole("button", { name: /alpha.md/ }).click();
  await panel.getByRole("button", { name: "Edit", exact: true }).click();
  await panel.getByRole("textbox", { name: "Markdown" }).fill("Edited alpha");
  await page.getByRole("button", { name: /Context window/ }).click();
  await page.getByRole("button", { name: "Memory files", exact: true }).click();
  await page.getByRole("button", { name: "ref.md", exact: true }).click();
  await expect(panel.getByText("Open reference: ref.md", { exact: true })).toBeVisible();
  expect(operations).toEqual(["GET alpha"]);
  await expect(panel.getByRole("textbox", { name: "Markdown" })).toHaveValue("Edited alpha");
  await panel.getByRole("button", { name: "Save", exact: true }).click();
  await expect(panel.getByText("Current reference", { exact: true })).toBeVisible();
  await expect(panel.getByText(/This file has changed since Coscribe read it/)).toBeVisible();
  expect(operations).toEqual(["GET alpha", "PUT alpha", "GET ref"]);
});

// The real service owns writes; this exercises the production path on a CI runner with its
// filesystem reservation support (no memory route mocks).
test("Memory saves and reopens only the active workspace's reviewed note", async ({ page }) => {
  test.setTimeout(120_000);
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!workspace, "Requires the isolated E2E workspace");
  const root = mkdtempSync(join(workspace!, "memory-dock-"));
  const names = ["Alpha", "Beta"].map(name => name + "-" + root.split(/[\\/]/).pop());
  const created: string[] = [];
  const send = async (url: string, body: unknown, method = "POST") =>
    page.evaluate(async ({ url, body, method }) => {
      const response = await fetch(url, {
        method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      return { status: response.status, body: await response.json() };
    }, { url, body, method });
  const picker = page.getByTitle("Choose this conversation's workspace");
  const panel = page.locator('[data-panel="memory"]');
  const goal = panel.getByRole("textbox", { name: "Initial goal" });
  const choose = async (name: string) => {
    await picker.click();
    await page.getByRole("menuitemradio", { name, exact: true }).click();
    await expect(picker).toHaveText(name);
  };
  await page.goto(freshThreadPath("memory-real"));
  await waitForConnected(page);
  try {
    for (const name of names) {
      const folder = join(root, name);
      mkdirSync(folder);
      const result = await send("/api/environments", { name, folders: [folder] });
      expect(result.status).toBe(200);
      created.push(result.body.id);
    }
    await choose(names[0]);
    await page.getByRole("button", { name: "Memory", exact: true }).click();
    await expect(panel.getByText(names[0], { exact: true })).toBeVisible();
    await goal.fill("Only Alpha");
    const savedGoal = page.waitForResponse(r => r.url().endsWith("/memory") && r.request().method() === "PUT");
    await panel.getByRole("button", { name: "Save", exact: true }).click();
    expect((await savedGoal).status()).toBe(200);
    await panel.getByRole("button", { name: "Create MEMORY.md" }).click();
    await panel.getByRole("textbox", { name: "Markdown" }).fill("Only Alpha notes");
    const savedFile = page.waitForResponse(r => r.url().endsWith("/memory/files/MEMORY.md") && r.request().method() === "PUT");
    await panel.getByRole("button", { name: "Save", exact: true }).click();
    expect((await savedFile).status()).toBe(200);
    expect(readFileSync(join(root, names[0], ".coscribe/memory/MEMORY.md"), "utf-8")).toContain("Only Alpha notes");
    await panel.getByRole("button", { name: "Memory", exact: true }).click();
    await goal.fill("Unsaved Alpha");
    await choose(names[1]);
    await expect(panel.getByText(names[1], { exact: true })).toBeVisible();
    await expect(goal).toHaveValue("");
    await expect(panel.locator('[title="MEMORY.md"]')).toHaveCount(0);
    await choose(names[0]);
    await expect(goal).toHaveValue("Unsaved Alpha");
    await panel.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(goal).toHaveValue("Only Alpha");
    await page.goto(freshThreadPath("memory-real-reopen"));
    await waitForConnected(page);
    await choose(names[0]);
    await page.getByRole("button", { name: "Memory", exact: true }).click();
    await expect(goal).toHaveValue("Only Alpha");
    await panel.getByRole("button", { name: /MEMORY.md/ }).click();
    await expect(panel.getByText("Only Alpha notes", { exact: true })).toBeVisible();
    await panel.getByRole("button", { name: "Close Memory" }).click();
    await expect(panel).toHaveCount(0);
    await page.locator('textarea[placeholder="Type / for commands"]').fill("Read my project notes [[stub-say memory-proof]]");
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("chat-log").getByText("memory-proof", { exact: true })).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: /Context window/ }).click();
    await page.getByRole("button", { name: "Memory files", exact: true }).click();
    await page.getByRole("button", { name: /\.coscribe\/memory\/MEMORY.md/ }).click();
    await expect(panel.getByText("Only Alpha notes", { exact: true })).toBeVisible();
    const openReference = async () => {
      await page.getByRole("button", { name: /Context window/ }).click();
      await page.getByRole("button", { name: "Memory files", exact: true }).click();
      await page.getByRole("button", { name: /\.coscribe\/memory\/MEMORY.md/ }).click();
    };
    await panel.getByRole("button", { name: "Memory", exact: true }).click();
    await panel.getByRole("button", { name: "Add file" }).click();
    await panel.getByRole("textbox", { name: "File name" }).fill("alpha");
    const draft = panel.getByRole("textbox", { name: "Markdown" });
    await draft.fill("Saved alpha");
    const createdTopic = page.waitForResponse(r => r.url().endsWith("/files/alpha.md") && r.request().method() === "PUT");
    await panel.getByRole("button", { name: "Save", exact: true }).click();
    expect((await createdTopic).status()).toBe(200);
    await panel.getByRole("button", { name: "Edit", exact: true }).click();
    await draft.fill("Unsaved alpha");
    const pending = panel.getByText("Open reference: MEMORY.md", { exact: true });
    const targetReads: string[] = [];
    page.on("request", r => { if (r.method() === "GET" && r.url().includes("/files/MEMORY.md?")) targetReads.push(r.url()); });
    await openReference();
    await expect(pending).toBeVisible();
    await expect(draft).toHaveValue("Unsaved alpha");
    expect(targetReads).toEqual([]);
    await panel.getByRole("button", { name: "Cancel reference" }).click();
    await expect(pending).toHaveCount(0);
    await expect(draft).toHaveValue("Unsaved alpha");
    await openReference();
    await panel.getByRole("button", { name: "Discard edits…" }).click();
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Cancel" }).click();
    await expect(draft).toHaveValue("Unsaved alpha");
    expect(targetReads).toEqual([]);
    // Saving the edited note must commit its own revision before fetching the queued reference.
    const savedTopic = page.waitForResponse(r => r.url().endsWith("/files/alpha.md") && r.request().method() === "PUT");
    await panel.getByRole("button", { name: "Save", exact: true }).click();
    expect((await savedTopic).status()).toBe(200);
    await expect(panel.getByText("Only Alpha notes", { exact: true })).toBeVisible();
    expect(targetReads).toHaveLength(1);
    const topicPath = join(root, names[0], ".coscribe/memory/alpha.md");
    expect(readFileSync(topicPath, "utf-8")).toBe("Unsaved alpha");
    await panel.getByRole("button", { name: "Memory", exact: true }).click();
    await panel.getByRole("button", { name: /alpha.md/ }).click();
    await panel.getByRole("button", { name: "Edit", exact: true }).click();
    await draft.fill("Keep this until I decide");
    await openReference();
    await expect(pending).toBeVisible();
    await choose(names[1]);
    await expect(goal).toHaveValue("");
    await expect(pending).toHaveCount(0);
    await choose(names[0]);
    await expect(draft).toHaveValue("Keep this until I decide");
    await expect(pending).toHaveCount(0);
    expect(targetReads).toHaveLength(1);
    await openReference();
    await panel.getByRole("button", { name: "Close Memory" }).click();
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Cancel" }).click();
    await expect(draft).toHaveValue("Keep this until I decide");
    await expect(pending).toBeVisible();
    writeFileSync(join(root, names[0], ".coscribe/memory/MEMORY.md"), "New current reference", "utf-8");
    await panel.getByRole("button", { name: "Discard edits…" }).click();
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Discard and open" }).click();
    await expect(panel.getByText(/This file has changed since Coscribe read it/)).toBeVisible();
    await expect(panel.getByText("New current reference", { exact: true })).toBeVisible();
    expect(targetReads).toHaveLength(2);
    expect(readFileSync(topicPath, "utf-8")).toBe("Unsaved alpha");
    await panel.getByRole("button", { name: "Memory", exact: true }).click();
    await panel.getByRole("button", { name: /alpha.md/ }).click();
    await panel.getByRole("button", { name: "Edit", exact: true }).click();
    await draft.fill("Discard on close");
    await openReference();
    await expect(pending).toBeVisible();
    await panel.getByRole("button", { name: "Close Memory" }).click();
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Discard changes" }).click();
    await expect(panel).toHaveCount(0);
    await page.getByRole("button", { name: "Memory", exact: true }).click();
    await expect(goal).toHaveValue("Only Alpha");
    await expect(pending).toHaveCount(0);
    await expect(draft).toHaveCount(0);
    expect(targetReads).toHaveLength(2);
    const ruleRequests: string[] = [];
    page.on("request", r => { if (r.url().endsWith("/rules")) ruleRequests.push(r.method()); });
    await picker.click();
    await page.getByRole("button", { name: "Edit " + names[1], exact: true }).click();
    await expect(page.getByText("Switch a conversation to this workspace to review its rules.", { exact: true })).toBeVisible();
    expect(ruleRequests).toEqual([]);
    await page.keyboard.press("Escape");
    await picker.click();
    await page.getByRole("button", { name: "Edit " + names[0], exact: true }).click();
    await page.getByRole("button", { name: /^Rules Review/ }).click();
    const rules = page.getByRole("dialog", { name: /^Rules/ });
    await rules.getByRole("button", { name: "Add a rule" }).click();
    const editor = page.getByRole("dialog", { name: "Add a rule" });
    await editor.getByRole("textbox", { name: "Description" }).fill("CI draft rule");
    await editor.getByRole("button", { name: "Action", exact: true }).click();
    await page.getByRole("menuitemradio", { name: "Write a file" }).click();
    await editor.getByRole("button", { name: "Applies to", exact: true }).click();
    await page.getByRole("menuitemradio", { name: "A folder and its subfolders" }).click();
    await editor.getByRole("textbox", { name: "Folder path" }).fill("drafts");
    await expect(editor.getByText("Write(drafts/**)", { exact: true })).toBeVisible();
    const savedRule = page.waitForResponse(r => r.url().endsWith("/rules") && r.request().method() === "PUT");
    await editor.getByRole("button", { name: "Save", exact: true }).click();
    expect((await savedRule).status()).toBe(200);
    await expect(rules.getByRole("button", { name: /CI draft rule/ })).toBeVisible();
    await rules.getByRole("button", { name: "Close rules" }).click();
    await page.getByRole("button", { name: /^Rules Review/ }).click();
    await expect(rules.getByRole("button", { name: /CI draft rule/ })).toBeVisible();
    await rules.getByRole("button", { name: "Close rules" }).click();
    await page.keyboard.press("Escape");
  } finally {
    for (const id of created) await send("/api/environments/" + id, {}, "DELETE");
    rmSync(root, { recursive: true, force: true });
  }
});
