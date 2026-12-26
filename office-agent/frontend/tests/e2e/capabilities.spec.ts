import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test("Settings > Capabilities: scripts on, commands off until confirmed", async ({ page }) => {
  await page.goto(freshThreadPath("capabilities"));
  await waitForConnected(page);

  await page.getByTitle("Settings").click();
  await page.getByRole("button", { name: "Capabilities", exact: true }).click();

  await expect(page.getByRole("switch", { name: "Run scripts" })).toHaveAttribute("aria-checked", "true");
  const commands = page.getByRole("switch", { name: "Run commands", exact: true });
  await expect(commands).toHaveAttribute("aria-checked", "false");

  // Turning commands on asks first; cancelling leaves them off.
  await commands.click();
  await expect(page.getByText("Turn on commands?")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(commands).toHaveAttribute("aria-checked", "false");

  await expect(page.getByRole("button", { name: "Workspace", exact: true })).toHaveCount(0);
});

test("Settings > Capabilities: files and artifacts are on, and Artifacts goes with files", async ({ page }) => {
  await page.goto(freshThreadPath("capabilities-files"));
  await waitForConnected(page);

  await page.getByTitle("Settings").click();
  await page.getByRole("button", { name: "Capabilities", exact: true }).click();

  const stored = () => page.evaluate(() => fetch("/api/capabilities").then((r) => r.json()));
  const files = page.getByRole("switch", { name: "Create and edit files" });
  const artifacts = page.getByRole("switch", { name: "Artifacts" });
  await expect(files).toHaveAttribute("aria-checked", "true");
  await expect(artifacts).toHaveAttribute("aria-checked", "true");

  await artifacts.click();
  await expect(artifacts).toHaveAttribute("aria-checked", "false");
  expect((await stored()).artifacts).toBe(false);
  await artifacts.click();
  await expect(artifacts).toHaveAttribute("aria-checked", "true");

  // With no files written, there is no artifact to make either.
  await files.click();
  await expect(files).toHaveAttribute("aria-checked", "false");
  await expect(artifacts).toHaveCount(0);
  expect((await stored()).files).toBe(false);
  await files.click();
  await expect(artifacts).toHaveAttribute("aria-checked", "true");
  expect(await stored()).toMatchObject({ files: true, artifacts: true });
});

test("Settings > Storage: shows what takes space and clears the script output", async ({ page }) => {
  test.skip(!process.env.COSCRIBE_E2E_WORKSPACE, "writes a file into the server's own folder");
  await page.goto(freshThreadPath("storage"));
  await waitForConnected(page);
  // The conversations have a folder of their own in the state folder.
  const { places } = await (await page.request.get("/api/storage")).json();
  const state = dirname(places.find((place: { id: string }) => place.id === "chat_database").folder);
  const output = join(state, "script-output", `e2e-${Math.random().toString(36).slice(2, 8)}.txt`);
  mkdirSync(join(state, "script-output"), { recursive: true });
  writeFileSync(output, "x".repeat(3 * 1024 * 1024));

  await page.getByTitle("Settings").click();
  await page.getByRole("button", { name: "Storage", exact: true }).click();
  const row = page.locator('[data-setting-label="Script output"]');
  await expect(page.getByTestId("size-script_output")).toContainText("MB");
  await expect(page.getByTestId("storage-total")).toContainText("MB");

  await row.getByRole("button", { name: "Clear · Script output" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  expect(existsSync(output)).toBe(true);
  await row.getByRole("button", { name: "Clear · Script output" }).click();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(row.getByRole("status")).toContainText("freed");
  await expect(page.getByTestId("size-script_output")).toHaveText("Empty");
  expect(existsSync(output)).toBe(false);

  await page.getByRole("button", { name: "Manage · LibreOffice" }).or(page.getByRole("button", { name: "Manage · Plugins" })).first().click();
  await expect(page.getByTestId("storage-total")).toHaveCount(0);
});
