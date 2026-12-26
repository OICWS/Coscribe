import { expect, test } from "@playwright/test";
import { buildSectionDeck, clickSlide, freshDeckName, goToSlide, WORKSPACE } from "./slides-helpers";
import { freshThreadPath, waitForConnected } from "./helpers";

const SVG = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1280 720'><rect width='1280' height='720' fill='#eef'/></svg>";

test("only the matching active build can show source pages, and moved deck cards disappear", async ({ page }) => {
  const old = "deck-new.pptx";
  const current = "deck.pptx";
  let exists = true;
  let send: (event: unknown) => void = () => {};
  await page.route("**/files/download?**", (route) => {
    const path = new URL(route.request().url()).searchParams.get("path");
    return path?.endsWith(".svg")
      ? route.fulfill({ body: SVG, contentType: "image/svg+xml" })
      : route.fulfill({ status: path === current || (path === old && exists) ? 200 : 404 });
  });
  await page.route(/\/slides\?path=/, (route) => route.fulfill({ status: 404, json: { error: "No deck" } }));
  await page.routeWebSocket("**/ws/**", (socket) => {
    const server = socket.connectToServer();
    socket.onMessage((message) => server.send(message));
    send = (event) => socket.send(JSON.stringify(event));
    server.onMessage((message) => {
      const event = JSON.parse(String(message));
      if (event.type === "history") event.entries = [
        { kind: "user", text: "Build a presentation" },
        { kind: "tool", tool_name: "write_file", arguments: { path: "pages/01-cover.svg" }, result: "Written" },
        { kind: "tool", tool_name: "BuildPresentation", arguments: { path: old, pages_dir: "pages" }, result: "Built" },
        { kind: "tool", tool_name: "write_file", arguments: { path: current }, result: "Written" },
      ];
      send(event);
    });
  });
  await page.goto(freshThreadPath("slides-drafts"));
  await waitForConnected(page);

  const card = page.getByTitle(`Open ${old}`, { exact: true });
  await expect(card).toBeVisible();
  send({ type: "turn_started", text: "Build a new version" });
  send({ type: "tool_started", tool_name: "BuildPresentation", arguments: { path: current, pages_dir: "pages" } });
  await card.click();
  await expect(page.getByText("No deck", { exact: true })).toBeVisible();
  await expect(page.getByText("1 page so far")).toHaveCount(0);

  await page.getByTitle(`Open ${current}`, { exact: true }).click();
  await expect(page.getByText(/1 page so far/)).toBeVisible();
  await expect(page.getByRole("img", { name: "01-cover.svg" })).toBeVisible();

  exists = false;
  send({ type: "tool_result", tool_name: "move_file", arguments: { source: old, destination: current }, result: { source: old, destination: current }, is_error: false });
  await expect(card).toHaveCount(0);
});

test("the first usable build stays open through checks and rebuilds without losing private typing", async ({ page }) => {
  test.skip(!WORKSPACE, "Requires a workspace for the deck");
  await page.setViewportSize({ width: 1600, height: 1100 });
  const name = freshDeckName();
  buildSectionDeck(name);
  const path = name + ".pptx";
  let send!: (event: unknown) => void;
  await page.routeWebSocket("**/ws/**", socket => {
    const server = socket.connectToServer();
    socket.onMessage(message => server.send(message));
    server.onMessage(message => socket.send(message));
    send = event => socket.send(JSON.stringify(event));
  });
  await page.goto(freshThreadPath("live-deck"));
  await waitForConnected(page);
  const tool = (tool_name: string, file: string, done = false) => send({
    type: done ? "tool_result" : "tool_started", tool_name,
    arguments: { path: file, pages_dir: name + "-pages" },
    ...(done ? { result: "ok", is_error: false } : {}),
  });
  send({ type: "turn_started", text: "Make a presentation" });
  tool("BuildPresentation", path);
  const card = page.getByTitle("Open " + path, { exact: true });
  await expect(card).toBeVisible();
  const first = await card.elementHandle();
  tool("BuildPresentation", path, true);
  tool("PreviewSlides", path);
  await expect(card).toContainText("AI is working");
  await card.click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  const insert = page.getByRole("button", { name: "New slide", exact: true });
  await expect(insert).toBeEnabled();
  await clickSlide(page, 260, 175, { dbl: true });
  const input = page.locator('[contenteditable="true"]');
  await expect(input).toBeFocused();
  await page.keyboard.insertText("private text");
  tool("PreviewSlides", path, true);
  tool("EditSlideText", "another.pptx");
  await expect(input).toContainText("private text");
  await expect(insert).toBeEnabled();
  tool("BuildPresentation", path);
  await expect(insert).toBeDisabled();
  await goToSlide(page, 2);
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByText("50%", { exact: true }).click();
  tool("BuildPresentation", path, true);
  await expect(insert).toBeEnabled();
  await expect(page.getByRole("button", { name: "Slide 2", exact: true })).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("button", { name: "Zoom 50%" })).toBeVisible();
  await expect(page.getByText("Slide 1 has an unsaved draft")).toBeVisible();
  expect(await first?.evaluate(node => node.isConnected)).toBe(true);
  await page.getByRole("button", { name: "Restore Viewer" }).click();
  send({ type: "tool_result", tool_name: "SendUserFile", arguments: { paths: [path] }, result: { sent: [{ path }] }, is_error: false });
  send({ type: "agent_message", text: "Done" });
  await expect(page.getByRole("group", { name: "Result", exact: true }).getByTitle("Open " + path)).toHaveCount(1);
  await expect(card).not.toContainText("AI is working");
  await expect(page.getByRole("button", { name: "Slide 2", exact: true })).toHaveAttribute("aria-current", "true");
});

test("#1382 a rebuilt slide selects nothing where the first click was", async ({ page }) => {
  test.skip(!WORKSPACE, "Requires a workspace for the deck");
  await page.setViewportSize({ width: 1600, height: 1100 });
  const name = freshDeckName();
  const path = name + ".pptx";
  const shape = (id: string, x: number, y: number) =>
    `<x-shape id="${id}" data-shape="rect" style="left:${x}px;top:${y}px;width:240px;height:200px;background:#D7A657"/>`;
  buildSectionDeck(name, `<section>${shape("red", 160, 200)}</section>`);
  let send!: (event: unknown) => void;
  await page.routeWebSocket("**/ws/**", socket => {
    const server = socket.connectToServer();
    socket.onMessage(message => server.send(message));
    server.onMessage(message => socket.send(message));
    send = event => socket.send(JSON.stringify(event));
  });
  await page.goto(freshThreadPath("rebuilt-deck"));
  await waitForConnected(page);
  const build = (done: boolean) => send({
    type: done ? "tool_result" : "tool_started", tool_name: "BuildPresentation",
    arguments: { path, pages_dir: name + "-pages" }, ...(done ? { result: "ok", is_error: false } : {}),
  });
  send({ type: "turn_started", text: "Make a presentation" });
  build(false);
  build(true);
  await page.getByTitle("Open " + path, { exact: true }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  const selection = page.locator("[data-selection]");
  const insert = page.getByRole("button", { name: "New slide", exact: true });
  await expect(insert).toBeEnabled();
  await clickSlide(page, 260, 300);
  await expect(selection).toBeVisible();
  await clickSlide(page, 1500, 900);
  await expect(selection).toHaveCount(0);

  build(false);
  await expect(insert).toBeDisabled();
  buildSectionDeck(name, `<section>${shape("green", 160, 200)}${shape("yellow", 1400, 800)}</section>`);
  build(true);
  await expect(insert).toBeEnabled();
  await expect(page.getByLabel(/^(Edit the slide|Slide editor)$/)).toBeVisible();
  // The slide's own read is what used to bring the selection back.
  await page.waitForLoadState("networkidle");
  await expect(selection).toHaveCount(0);
  await clickSlide(page, 1500, 900);
  await expect(selection).toBeVisible();
});
