import { expect, test, type Page, type Route } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";
import { WORKSPACE, clickSlide, describeSource, freshDeckName, openSectionDeck, pageSource } from "./slides-helpers";

/** Records, from the first paint on, whether anything visible said the conversation was loading:
 * the old bar's text outside the screen-reader-only status, or the conversation's drawn skeleton. */
async function watchForLoading(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const seen = { bar: false, skeleton: false };
    (window as unknown as { __loading: typeof seen }).__loading = seen;
    const check = () => {
      for (const el of document.querySelectorAll("body *")) {
        if (el.closest(".sr-only") || !(el instanceof HTMLElement) || el.offsetParent === null) continue;
        if (el.childElementCount === 0 && el.textContent?.includes("Loading conversation")) seen.bar = true;
        if (el.dataset.testid === "conversation-skeleton" && el.childElementCount > 0) seen.skeleton = true;
      }
    };
    new MutationObserver(check).observe(document, { childList: true, subtree: true, characterData: true });
  });
}

const sawLoading = (page: Page) => page.evaluate(() => (window as unknown as { __loading: { bar: boolean; skeleton: boolean } }).__loading);

test("New session opens its empty page with no loading bar or skeleton", async ({ page }) => {
  await watchForLoading(page);
  await page.goto(freshThreadPath("loading-new"));
  await waitForConnected(page);
  await page.getByTitle("Pin navigation open").click();
  await page.evaluate(() => Object.assign((window as unknown as { __loading: object }).__loading, { bar: false, skeleton: false }));
  await page.getByRole("button", { name: "New session", exact: true }).click();
  await expect(page.locator("h1")).not.toHaveText("");
  await expect(page.locator("textarea")).toBeVisible();
  expect(await sawLoading(page)).toEqual({ bar: false, skeleton: false });
});

test("an existing conversation shows its skeleton until its history arrives", async ({ page }) => {
  const path = freshThreadPath("loading-old");
  await page.goto(path);
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });

  // Hold back what the server sends so the wait lasts long enough to see.
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.routeWebSocket(/\/ws\//, (ws) => {
    const server = ws.connectToServer();
    server.onMessage((message) => void held.then(() => ws.send(message)));
    ws.onMessage((message) => server.send(message));
  });
  await page.reload();
  const skeleton = page.getByTestId("conversation-skeleton");
  await expect(skeleton.locator("span").first()).toBeVisible();
  await expect(page.getByText("Retry conversation")).toHaveCount(0);
  release();
  await expect(skeleton).toHaveCount(0);
  await expect(page.getByText("Reply with just OK.")).toBeVisible();
});

test("a running call seen before the history stays in place when the history arrives", async ({ page }) => {
  const path = freshThreadPath("loading-live-row");
  await page.goto(path);
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });

  // The server reads the history while a call starts, so the call's event comes first.
  const call = { tool_name: "CheckDocument", arguments: { path: "report.docx" } };
  let release!: () => void;
  let finish!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  const ended = new Promise<void>((resolve) => { finish = resolve; });
  await page.routeWebSocket(/\/ws\//, (ws) => {
    const server = ws.connectToServer();
    ws.onMessage((message) => server.send(message));
    server.onMessage((message) => {
      const event = JSON.parse(String(message));
      if (event.type === "state") return ws.send(JSON.stringify({ ...event, turn_in_flight: true }));
      if (event.type !== "history") return ws.send(message);
      ws.send(JSON.stringify({ type: "tool_started", ...call }));
      void held.then(() => ws.send(message));
      void ended.then(() => ws.send(JSON.stringify({ type: "tool_result", ...call, result: { path: "report.docx" }, is_error: false })));
    });
  });
  await page.reload();
  const log = page.getByTestId("chat-log");
  const row = log.getByRole("button", { name: /report\.docx/ });
  await expect(row).toHaveCount(1);
  await expect(log.getByTestId("history-skeleton").locator("span").first()).toBeVisible();
  await expect(page.getByText("Still loading this conversation. It appears here by itself.")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("Retry conversation")).toHaveCount(0);
  release();
  await expect(log.getByText("Reply with just OK.")).toBeVisible();
  await expect(log.getByTestId("history-skeleton")).toHaveCount(0);
  await expect(row).toHaveCount(1);
  finish();
  await expect(row).toHaveText(/^Checked report\.docx/);
  await expect(row).toHaveCount(1);
});

// An answer that comes late or as an error, while the person has already gone on: what they typed,
// chose or opened since stays. The requests are held back or refused here; the rest is the real app.

/** Holds the requests that match until `release`, which lets them reach the server. */
async function hold(page: Page, url: string, method: string) {
  const waiting: Route[] = [];
  let open = false;
  await page.route(url, async (route) => {
    if (open || route.request().method() !== method) return route.fallback();
    waiting.push(route);
  });
  return {
    waiting: () => waiting.length,
    release: async () => {
      open = true;
      await Promise.all(waiting.map((route) => route.fallback()));
    },
  };
}

const refuse = (page: Page, url: string, method: string) =>
  page.route(url, (route) => (route.request().method() === method ? route.fulfill({ status: 503, json: { error: "Storage is busy" } }) : route.fallback()));

const makeTask = async (page: Page, data: object) => {
  const made = await (await page.request.post("/api/scheduled-tasks", { data: { at: "", prompt: "Say hello", ...data } })).json();
  expect(made.trigger_id, JSON.stringify(made)).toBeTruthy();
  return made.trigger_id as string;
};
const dropTask = (page: Page, id: string) => page.request.delete(`/api/scheduled-tasks/${id}`);
const threadOf = (page: Page) => new URL(page.url()).searchParams.get("thread");

test("a fork that is ready after the person went elsewhere does not pull them back", async ({ page }) => {
  await page.goto(freshThreadPath("late-fork"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Hello");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("chat-log")).toContainText("Hello");
  await expect(page.getByRole("button", { name: "Stop" })).toHaveCount(0);
  const fork = await hold(page, "**/fork", "POST");
  await page.locator("textarea").fill("/fork Copy");
  await page.keyboard.press("Enter");
  await expect.poll(fork.waiting).toBe(1);
  await page.keyboard.press("Control+Shift+O");
  await page.evaluate(() => {
    const url = new URL(location.href);
    url.searchParams.set("thread", "went-elsewhere");
    history.pushState(null, "", url);
    dispatchEvent(new PopStateEvent("popstate"));
  });
  const answered = page.waitForResponse("**/fork");
  await fork.release();
  await answered;
  await page.waitForTimeout(500);
  expect(threadOf(page)).toBe("went-elsewhere");
});

test("Run now that fails says so on the task's page and can be pressed again", async ({ page }) => {
  const id = await makeTask(page, { name: "e2e run refused", kind: "manual" });
  try {
    await refuse(page, `**/api/scheduled-tasks/${id}/run`, "POST");
    await page.goto(`/?view=scheduled&task=${id}`);
    const run = page.getByRole("button", { name: /Run now/ });
    await run.click();
    await expect(page.getByRole("alert")).toContainText("Storage is busy");
    await expect(run).toBeEnabled();
  } finally {
    await dropTask(page, id);
  }
});

test("a one-time and an hourly task keep when they run through a rename in the form", async ({ page }) => {
  const once = { kind: "once", at: `${new Date().getFullYear() + 1}-04-25T10:15` };
  const hourly = { kind: "hourly", at: "00:45", start_date: `${new Date().getFullYear() + 1}-03-01` };
  for (const schedule of [once, hourly]) {
    const id = await makeTask(page, { name: "e2e schedule", ...schedule });
    try {
      const before = (await (await page.request.get("/api/scheduled-tasks")).json()).find((t: { trigger_id: string }) => t.trigger_id === id);
      await page.goto(`/?view=scheduled&task=${id}`);
      await page.getByRole("button", { name: "Edit", exact: true }).first().click();
      const save = page.getByRole("button", { name: "Save", exact: true });
      await page.locator('input[value="e2e schedule"]').fill("e2e renamed");
      await save.click();
      await expect(save).toHaveCount(0);
      const after = (await (await page.request.get("/api/scheduled-tasks")).json()).find((t: { trigger_id: string }) => t.trigger_id === id);
      expect(after.name).toBe("e2e renamed");
      expect(after.schedule).toEqual(before.schedule);
      expect(after.next_run_at).toBe(before.next_run_at);
    } finally {
      await dropTask(page, id);
    }
  }
});

test("a task's notes typed while they were still loading or saving stay", async ({ page }) => {
  const id = await makeTask(page, { name: "e2e notes", kind: "manual" });
  try {
    await page.request.put(`/api/scheduled-tasks/${id}/notes`, { data: { notes: "Stored" } });
    const reading = await hold(page, `**/api/scheduled-tasks/${id}/notes`, "GET");
    await page.goto(`/?view=scheduled&task=${id}`);
    await expect.poll(reading.waiting).toBeGreaterThan(0);
    await reading.release();
    const notes = page.locator("textarea").filter({ hasText: "Stored" });
    await expect(notes).toBeEnabled();
    const box = page.locator("textarea").first();
    await box.fill("First");
    const saving = await hold(page, `**/api/scheduled-tasks/${id}/notes`, "PUT");
    await box.blur();
    await expect.poll(saving.waiting).toBe(1);
    await box.fill("First and second");
    await saving.release();
    await expect.poll(async () => (await (await page.request.get(`/api/scheduled-tasks/${id}/notes`)).json()).notes).toBe("First");
    await expect(box).toHaveValue("First and second");
    await box.blur();
    await expect.poll(async () => (await (await page.request.get(`/api/scheduled-tasks/${id}/notes`)).json()).notes).toBe("First and second");
  } finally {
    await dropTask(page, id);
  }
});

test("two windows each pin an artifact and both stay pinned", async ({ page, context }) => {
  const listed = ["Budget", "Orders"].map((name) => ({ id: name, path: `${name}.docx`, location: `/w/${name}.docx`, name, kind: "docs", modified_at: new Date().toISOString(), excerpt: null }));
  await context.route("**/api/artifacts", (route) => route.fulfill({ json: listed }));
  const other = await context.newPage();
  for (const window of [page, other]) {
    await window.goto(`${freshThreadPath("pins")}&view=artifacts`);
    await expect(window.getByRole("button", { name: "Open Budget" })).toBeVisible();
  }
  const pin = async (window: Page, name: string) => {
    await window.getByRole("button", { name: `Open ${name}` }).hover();
    await window.getByRole("button", { name: `Options for ${name}` }).click();
    await window.getByRole("menuitem", { name: /^Pin/ }).click();
  };
  await pin(page, "Budget");
  await pin(other, "Orders");
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("coscribe.pinnedArtifacts") ?? "[]").sort())).toEqual(["Budget", "Orders"]);
});

test("what is typed while a slide's table is still being read all reaches the cell", async ({ page }) => {
  test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
  await page.setViewportSize({ width: 1600, height: 1200 });
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await clickSlide(page, 385, 500, { dbl: true });
  // No wait for the caret: a person starts typing at once.
  await page.keyboard.type("Gamma");
  await expect(page.locator('td[contenteditable="true"]').first()).toBeVisible();
  await expect(page.locator("td:focus")).toHaveText("Gamma");
  await clickSlide(page, 1700, 1000);
  await expect.poll(async () => (await describeSource(page, pageSource(name, "01-panels.html"))).cells[1][0]).toBe("Gamma");
});
