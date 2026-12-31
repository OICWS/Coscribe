import { randomUUID } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

test("Discover lists hosted connectors with their icons, and a page shows tools and who makes it", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Plugins", exact: true }).click();
  await page.getByText("Connectors", { exact: true }).first().click();

  // Yours holds only what was added.
  await expect(page.getByRole("button", { name: "Open Canva" })).toHaveCount(0);

  await page.getByRole("button", { name: "Find and add more plugins" }).click();
  await page.getByRole("button", { name: "Connectors", exact: true }).click();
  const market = page.locator("section").filter({ has: page.getByRole("heading", { name: "Popular plugins" }) });
  await market.getByRole("button", { name: "Show all" }).click();
  for (const name of ["Canva", "Notion", "Atlassian", "ClickUp", "Miro", "monday.com", "Zapier", "Microsoft Learn"]) {
    const card = page.getByRole("button", { name: `Open ${name}` });
    await expect(card).toBeVisible();
    // The service's own icon, not a letter.
    await expect(card.locator("img")).toHaveCount(1);
  }

  // Every connector has its own icon, none a letter.
  const cards = market.getByRole("button", { name: /^Open / });
  expect(await cards.count()).toBeGreaterThan(20);
  expect(await cards.locator("img").count()).toBe(await cards.count());

  await page.getByRole("button", { name: "Open Canva" }).click();
  await expect(page.getByRole("heading", { name: "Tools" })).toBeVisible();
  await expect(page.getByText("autofill-design", { exact: true })).toBeVisible();
  await expect(page.getByText("export-design", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Show all 46" }).click();
  await expect(page.getByText("export-design", { exact: true })).toBeVisible();
  await expect(page.getByText("https://mcp.canva.com/mcp")).toBeVisible();
  await expect(page.getByText("Made by")).toBeVisible();
  await expect(page.getByRole("link", { name: "Privacy policy" })).toBeVisible();
});

test("the marketplace keeps a connector detail wide and returns to the same card and scroll position", async ({ page }) => {
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Settings").click();
  await button("Plugins").click();
  await button("Find and add more plugins").click();
  await button("Connectors").click();
  const popular = page.locator("section").filter({ has: page.getByRole("heading", { name: "Popular plugins" }) });
  const showAll = popular.getByRole("button", { name: "Show all" });
  await showAll.click();
  const card = popular.getByRole("button", { name: /^Open / }).last();
  await card.scrollIntoViewIfNeeded();
  const name = await card.getAttribute("aria-label");
  const before = await card.boundingBox();
  await card.click();
  const back = button("Popular plugins");
  await expect(back).toBeVisible();
  await expect(page.locator("nav").filter({ has: button("Plugins") })).toBeHidden();
  await back.click();
  const original = button(name!);
  await expect(original).toBeFocused();
  await expect(original).toBeInViewport();
  expect((await original.boundingBox())!.y).toBeCloseTo(before!.y, 0);
  const search = page.getByRole("searchbox", { name: "Search", exact: true });
  await search.fill("HubSpot");
  const setup = button("Open HubSpot").getByText("Needs setup");
  await expect(setup).toBeInViewport();
  const add = button("Add HubSpot");
  await add.click();
  await expect(page.getByRole("heading", { name: "Set up HubSpot" })).toBeVisible();
  await back.click();
  await expect(add).toBeFocused();
  await expect(search).toHaveValue("HubSpot");
  await button("Plugins").click();
  await expect(showAll).toBeFocused();
  await expect(button("Connectors")).toHaveAttribute("aria-pressed", "true");
  await expect(original).toHaveCount(0);
  await button("Your plugins").click();
  await expect(button("Find and add more plugins")).toBeFocused();
  await expect(button("Plugins")).toBeVisible();
});

test("the connector menu stays inside a narrow Plugins panel across resizes with reduced motion", async ({ page }) => {
  const name = "menu_" + randomUUID().slice(0, 8);
  const added = await page.request.post("/api/mcp/servers", {
    data: {
      name,
      command: process.env.COSCRIBE_E2E_PYTHON ?? "python",
      args: [fileURLToPath(new URL("./fixtures/inbox_mcp.py", import.meta.url))],
      env: { INBOX_FILE: join(tmpdir(), name + ".json") },
    },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  try {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 320, height: 760 });
    await page.goto("/");
    const button = (label: string) => page.getByRole("button", { name: label, exact: true });
    await button("Settings").click();
    await button("Plugins").click();
    await button("Connectors").click();
    const trigger = button("Options for " + name);
    await trigger.click();
    const menu = page.getByRole("menu");
    const panel = page.locator("[data-settings-scroll]").last();
    for (const width of [320, 760, 320]) {
      await page.setViewportSize({ width, height: 760 });
      await expect(menu).toBeInViewport({ ratio: 1 });
      await expect.poll(() => panel.evaluate(p => p.scrollWidth - p.clientWidth)).toBe(0);
      // The navigation rail collapses after the window changes size. A menu
      // fitted before that second layout can leave its own labels clipped.
      await expect.poll(() => menu.evaluate(m => m.scrollWidth - m.clientWidth)).toBe(0);
    }
    await page.keyboard.press("End");
    await expect(menu.getByRole("menuitem").last()).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
  } finally {
    await page.request.delete("/api/mcp/servers/" + name);
  }
});
