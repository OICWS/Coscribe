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
