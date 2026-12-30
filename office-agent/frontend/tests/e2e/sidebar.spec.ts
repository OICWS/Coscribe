import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

async function startThread(page: Page, prefix: string): Promise<string> {
  const path = freshThreadPath(prefix);
  await page.goto(path);
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });
  return new URL(path, "http://x").searchParams.get("thread") ?? "";
}

test("sessions can be grouped, filtered, archived and brought back", async ({ page, request }) => {
  const first = await startThread(page, "side-a");
  const second = await startThread(page, "side-b");
  try {
    await page.getByTitle("Pin navigation open").click();
    const rows = page.getByTestId("thread-row");
    await expect(rows.first()).toBeVisible();

    await expect(rows.first()).toHaveAttribute("data-status", "idle");
    const options = rows.first().getByRole("button", { name: /^Options for/ });
    await page.getByTitle("Filter sessions").hover();
    await expect(rows.first().getByRole("img")).toHaveCount(0);
    await expect(options).toHaveCSS("opacity", "0");
    await rows.first().hover();
    await expect(options).toHaveCSS("opacity", "1");
    await expect(rows.nth(1).getByRole("button", { name: /^Options for/ })).toHaveCSS("opacity", "0");
    await options.click();
    await page.getByRole("menuitem", { name: "Move to group" }).click();
    await page.getByRole("menuitem", { name: "New group…" }).click();
    await page.getByLabel("New group name").fill("E2E group");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: /^E2E group/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Ungrouped/ })).toBeVisible();

    // The group can be collapsed.
    const header = page.getByRole("button", { name: /^E2E group/ });
    await header.click();
    await expect(header).toHaveAttribute("aria-expanded", "false");
    await header.click();

    // Drag a session between groups and back.
    const inGroup = page.locator('[data-testid="thread-section"][data-group="E2E group"]').getByTestId("thread-row");
    const ungrouped = page.locator('[data-testid="thread-section"][data-group=""]');
    await expect(inGroup).toHaveCount(1);
    await ungrouped.getByTestId("thread-row").first().dragTo(header);
    await expect(inGroup).toHaveCount(2);
    await inGroup.first().dragTo(page.getByRole("button", { name: /^Ungrouped/ }));
    await expect(inGroup).toHaveCount(1);

    // Archive the first row: it leaves the list and shows under Archived.
    const before = await rows.count();
    await rows.first().click({ button: "right" });
    await page.getByRole("menuitem", { name: "Archive" }).click();
    await expect(rows).toHaveCount(before - 1);
    await page.getByTitle("Filter sessions").click();
    await page.getByRole("menuitemradio", { name: "Archived" }).click();
    await expect(rows.first()).toBeVisible();
    const archived = await rows.count();

    // Unarchive from there.
    await rows.first().click({ button: "right" });
    await page.getByRole("menuitem", { name: "Unarchive" }).click();
    await expect(rows).toHaveCount(archived - 1);
    await page.getByTitle("Filter sessions").click();
    await page.getByRole("menuitemradio", { name: "All" }).click();
    await expect(rows).toHaveCount(before);
  } finally {
    for (const id of [first, second]) await request.delete(`/api/threads/${id}`);
    await request.delete("/api/thread-groups/E2E%20group");
  }
});

test("a deleted session shows it is being deleted, then leaves; a failed delete says so", async ({ page, request }) => {
  const first = await startThread(page, "del-a");
  const second = await startThread(page, "del-b");
  try {
    // Reply titles and update timestamps can coincide. Name the two routed sessions explicitly.
    for (const id of [first, second]) {
      const result = await page.request.post(`/api/threads/${id}/rename`, { data: { title: id } });
      expect(result.ok()).toBe(true);
    }
    await page.reload();
    await waitForConnected(page);
    await page.getByTitle("Pin navigation open").click();
    const rows = page.getByTestId("thread-row");
    const row = (id: string) => rows.filter({ hasText: id });
    await expect(row(first)).toBeVisible();
    await expect(row(second)).toBeVisible();
    const before = await rows.count();

    // Held until the row has shown that it is being deleted.
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route(`**/api/threads/${first}`, async (route) => {
      if (route.request().method() === "DELETE") await held;
      await route.continue();
    });
    await page.route(`**/api/threads/${second}`, (route) =>
      route.request().method() === "DELETE" ? route.fulfill({ status: 500, json: { error: "x" } }) : route.continue(),
    );
    const deleteRow = async (id: string) => {
      await row(id).click({ button: "right" });
      await page.getByRole("menuitem", { name: "Delete" }).click();
      const [sent] = await Promise.all([
        page.waitForRequest((req) =>
          req.method() === "DELETE" && new URL(req.url()).pathname === `/api/threads/${id}`,
        ),
        page.getByRole("button", { name: "Delete", exact: true }).click(),
      ]);
      return sent;
    };

    const removing = await deleteRow(first);
    try {
      await expect(row(first)).toHaveAttribute("data-deleting", "true");
      await expect(row(first)).toHaveText(/Deleting…/);
    } finally {
      release();
    }
    expect((await removing.response())?.ok()).toBe(true);
    await expect(row(first)).toHaveCount(0);
    await expect(rows).toHaveCount(before - 1);

    const failing = await deleteRow(second);
    expect((await failing.response())?.status()).toBe(500);
    await expect(row(second)).toContainText("Not deleted");
    await expect(rows).toHaveCount(before - 1);
  } finally {
    for (const id of [first, second]) await request.delete(`/api/threads/${id}`);
  }
});

test("Sessions opens in the active workspace and can show all workspaces", async ({ page }) => {
  const first = await startThread(page, "primary");
  const name = `Reports ${first}`;
  const title = `Primary ${first}`;
  const env = await page.evaluate(async ({ first, name, title }) => {
    const headers = { "Content-Type": "application/json" };
    const renamed = await fetch(`/api/threads/${first}/rename`, {
      method: "POST", headers, body: JSON.stringify({ title }),
    });
    if (!renamed.ok) throw new Error(await renamed.text());
    const created = await fetch("/api/environments", {
      method: "POST", headers, body: JSON.stringify({ name }),
    });
    if (!created.ok) throw new Error(await created.text());
    return created.json() as Promise<{ id: string }>;
  }, { first, name, title });
  const path = freshThreadPath("reports");
  const second = new URL(path, "http://x").searchParams.get("thread") ?? "";
  try {
    await page.goto(path);
    await waitForConnected(page);
    const picker = page.getByTitle("Choose this conversation's workspace");
    await picker.click();
    await page.getByRole("menuitemradio", { name, exact: true }).click();
    await expect(picker).toHaveText(name);
    await page.locator("textarea").fill("Summarize the reports.");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();

    await page.getByTitle("Pin navigation open").click();
    await page.getByRole("button", { name: "View all", exact: true }).click();
    const rows = page.getByTestId("session-row");
    await expect(page.getByRole("button", { name, exact: true })).toHaveAttribute("aria-pressed", "true");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText(name);
    await page.getByRole("button", { name: "All workspaces", exact: true }).click();
    await expect(rows.filter({ hasText: title })).toBeVisible();
  } finally {
    await page.evaluate(async ({ first, second, environment }) => {
      for (const id of [first, second]) await fetch(`/api/threads/${id}`, { method: "DELETE" });
      await fetch(`/api/environments/${environment}`, { method: "DELETE" });
    }, { first, second, environment: env.id });
  }
});
