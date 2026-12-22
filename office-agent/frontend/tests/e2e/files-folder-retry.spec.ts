import { randomUUID } from "node:crypto";
import { mkdirSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");

test("reopening a folder retries a failed listing without rereading successful folders", async ({ page }) => {
  const name = `quarterly-${randomUUID().slice(0, 8)}`;
  const folder = join(workspace, name);
  const siblingName = `archive-${name}`;
  const sibling = join(workspace, siblingName);
  mkdirSync(sibling);
  writeFileSync(join(sibling, "brief.md"), "# Archived brief\n");
  mkdirSync(folder);
  writeFileSync(join(folder, "brief.md"), "# Quarterly brief\n");
  try {
    await page.goto(freshThreadPath("folder-retry"));
    await waitForConnected(page);
    await page.locator("textarea").fill("Reply with just the word ok.");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    const opener = panel.getByRole("button", { name, exact: true });
    const archived = panel.getByRole("button", { name: siblingName, exact: true });
    const brief = opener.locator("..").getByRole("button", { name: "brief.md", exact: true });
    const savedBrief = archived.locator("..").getByRole("button", { name: "brief.md", exact: true });
    let requests = 0;
    let siblingRequests = 0;
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.endsWith("/workspace/0/list") && url.searchParams.get("path") === siblingName) siblingRequests++;
    });
    await page.route(url => url.pathname.endsWith("/workspace/0/list") && url.searchParams.get("path") === name, route => {
      requests++;
      return requests === 1
        ? route.fulfill({ status: 503, json: { error: "Folder temporarily unavailable" } })
        : route.continue();
    });

    await opener.click();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeVisible();
    await archived.click();
    await savedBrief.click();
    await expect(panel.getByRole("heading", { name: "Archived brief" })).toBeVisible();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeVisible();
    expect(requests).toBe(1);
    await opener.click();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeHidden();
    await opener.click();
    await expect(brief).toBeVisible();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeHidden();
    await brief.click();
    await expect(panel.getByRole("heading", { name: "Quarterly brief" })).toBeVisible();
    await opener.click();
    await opener.click();
    await expect(brief).toBeVisible();
    await archived.click();
    await archived.click();
    await expect(savedBrief).toBeVisible();
    expect(requests).toBe(2);
    expect(siblingRequests).toBe(1);
  } finally {
    unlinkSync(join(folder, "brief.md"));
    rmdirSync(folder);
    unlinkSync(join(sibling, "brief.md"));
    rmdirSync(sibling);
  }
});
