import { expect, test, type Page } from "@playwright/test";
import type { HistoryEntry, WsServerEvent } from "../../src/types/wire";
import { freshThreadPath, waitForConnected } from "./helpers";

// The task list the model keeps shows as one card under the latest change to it, folds into one
// line once every item is done, and is a list in the Plan panel.
test("a task list follows its changes down the conversation and folds when done", async ({ page }) => {
  await page.goto(freshThreadPath("plan-panel"));
  await waitForConnected(page);
  const send = async (text: string) => {
    await page.locator("textarea").fill(text);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
  };
  const log = page.getByTestId("chat-log");

  await send('start [[stub-tool task_create {"content":"Draft the memo"}]]');
  await expect(log.getByText("Draft the memo", { exact: true })).toBeVisible();
  await expect(log.getByRole("img", { name: "To do" })).toBeVisible();

  // A second change, a turn later: the card moves down, and the first place keeps no copy.
  await send('more [[stub-tool task_create {"content":"Send it"}]]');
  await expect(log.getByText("Draft the memo", { exact: true })).toHaveCount(1);
  await expect(log.getByText("Steps · 0 of 2 done")).toBeVisible();
  const top = async (text: string | RegExp) => (await log.getByText(text, { exact: true }).first().boundingBox())?.y ?? 0;
  expect(await top("Draft the memo")).toBeGreaterThan(await top(/^more /));

  await send('finish [[stub-tool task_update {"task_id":"1","status":"completed"}]]');
  await send('last [[stub-tool task_update {"task_id":"2","status":"completed"}]]');
  const done = log.getByRole("button", { name: /2 steps done/ });
  await expect(done).toBeVisible();
  await expect(log.getByText("Draft the memo", { exact: true })).toHaveCount(0);
  await done.click();
  await expect(log.getByRole("img", { name: "Done" })).toHaveCount(2);

  await page.getByTitle("Plan", { exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tasks" })).toBeVisible();
  const list = page.getByRole("heading", { name: "Tasks" }).locator("xpath=following-sibling::ol");
  await expect(list).toContainText("Draft the memo");
  await expect(list.getByRole("img", { name: "Done" })).toHaveCount(2);
});

// A background task started while an item is in progress shows under that item with its state,
// and opens in the Background tasks panel.
test("an item lists the background task it started, and opens it", async ({ page }) => {
  test.setTimeout(240_000);
  await page.goto(freshThreadPath("plan-bg"));
  await waitForConnected(page);
  const log = page.getByTestId("chat-log");
  // Send can still belong to the previous turn. Only this turn's reply can
  // signal completion, including when a tool first needs approval.
  const send = async (text: string, reply: string) => {
    await page.locator("textarea").fill(`${text} [[stub-say ${reply}]]`);
    await page.keyboard.press("Enter");
    const approve = page.getByRole("button", { name: "Approve", exact: true });
    const answer = log.getByText(reply, { exact: true });
    await expect(approve.or(answer)).toBeVisible({ timeout: 180_000 });
    if (await approve.isVisible()) await approve.click();
    await expect(answer).toBeVisible({ timeout: 180_000 });
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible({ timeout: 180_000 });
  };

  await send('plan [[stub-tool task_create {"content":"Crunch the numbers"}]]', "Plan created");
  await expect(log.getByText("Crunch the numbers", { exact: true })).toBeVisible();
  await send('go [[stub-tool task_update {"task_id":"1","status":"in_progress"}]]', "Plan updated");
  await expect(log.getByRole("img", { name: "In progress at last update" })).toBeVisible();
  await send('start [[stub-tool run_background_script {"language":"python","script":"print(42)","description":"Crunch"}]]', "Script started");

  const started = log.getByRole("button", { name: /^Background task · / });
  await expect(started).toBeVisible({ timeout: 60_000 });
  await expect(started).toHaveText(/· (running|done)$/, { timeout: 60_000 });
  // The earlier snapshot stays in place. Only the new card owns the link.
  const steps = log.getByText("Crunch the numbers", { exact: true });
  await expect(steps).toHaveCount(2);
  await expect(steps.last().locator("..").getByRole("button", { name: /^Background task · / })).toBeVisible();
  await started.click();
  await expect(page.getByText("Crunch").last()).toBeVisible();
});

// A plan put to the person outside plan mode opens the Plan panel, where its task list is edited
// before Accept; the server keeps the edited list, so it comes back after a reload.
test("the task list of a plan under review is edited before it is accepted", async ({ page }) => {
  await page.goto(freshThreadPath("plan-edit"));
  await waitForConnected(page);
  const send = async (text: string) => {
    await page.locator("textarea").fill(text);
    await page.keyboard.press("Enter");
  };
  const idle = page.getByRole("button", { name: "Send", exact: true });

  await send('a [[stub-tool task_create {"content":"Draft the memo"}]]');
  await expect(idle).toBeVisible();
  await send('b [[stub-tool task_create {"content":"Send it"}]]');
  await expect(idle).toBeVisible();
  await send('plan [[stub-tool exit_plan_mode {"plan":"# Memo plan\\n\\n1. Draft\\n2. Send"}]]');

  const card = page.getByTestId("chat-log");
  await expect(card.getByText("Claude proposed a plan")).toBeVisible();
  await expect(card.getByText("Memo plan", { exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Step 1" }).fill("Draft a short memo");
  await page.getByRole("checkbox", { name: "Do step 2" }).uncheck();
  await page.getByRole("button", { name: "Add a step" }).click();
  await page.getByRole("textbox", { name: "Step 3" }).fill("Check it");
  await page.getByRole("button", { name: "Move step 3 up" }).click();
  await expect(card.getByText("You changed the task list")).toBeVisible();

  await card.getByRole("button", { name: "Accept", exact: true }).click();
  await expect(card.getByText("Accepted", { exact: true })).toBeVisible();

  const list = page.getByRole("heading", { name: "Tasks" }).locator("xpath=following-sibling::ol");
  await expect(list).toHaveText(/Draft a short memo.*Check it/);
  await expect(list).not.toContainText("Send it");

  await expect(idle).toBeVisible();
  await page.reload();
  await waitForConnected(page);
  await page.getByTitle("Plan", { exact: true }).click();
  const replayed = page.getByRole("heading", { name: "Tasks" }).locator("xpath=following-sibling::ol");
  await expect(replayed).toHaveText(/Draft a short memo.*Check it/);
  await expect(replayed).not.toContainText("Send it");
});

const tasks = [1, 2, 3, 4].map(id => ({ id: String(id), content: `Step ${id}`, status: "pending" }));
const list = { tool_name: "TaskList", arguments: {}, result: tasks, is_error: false };
const update = { tool_name: "TaskUpdate", arguments: { task_id: "1", status: "completed" } };
const failure = { ...update, result: "Could not save Step 1: the task store is read-only.", is_error: true };
const success = { ...update, result: { ...tasks[0], status: "completed" }, is_error: false };

async function planEvents(page: Page, view: string, history: HistoryEntry[]) {
  let send!: (event: WsServerEvent) => void;
  await page.route("**/api/config", async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), COSCRIBE_CONVERSATION_VIEW: view } });
  });
  await page.routeWebSocket("**/ws/**", socket => {
    const server = socket.connectToServer();
    send = event => socket.send(JSON.stringify(event));
    server.onMessage(message => {
      const event = JSON.parse(String(message));
      if (event.type === "history") event.entries = history;
      socket.send(JSON.stringify(event));
    });
  });
  return (event: WsServerEvent) => send(event);
}

for (const view of ["detailed", "simple"]) {
  test(`failed TaskUpdate restores the four steps in chat and Plan (${view})`, async ({ page }) => {
    const history: HistoryEntry[] = [{ kind: "user", text: "Check the four steps." }, { kind: "tool", ...list }];
    const send = await planEvents(page, view, history);
    const chat = page.getByTestId("chat-log");
    const plan = page.locator("section").filter({ has: page.getByRole("heading", { name: "Tasks", exact: true }) });
    const openPlan = async () => {
      await waitForConnected(page);
      await expect(chat.getByText("Step 1", { exact: true })).toBeVisible();
      if (!await plan.isVisible()) await page.getByTitle("Plan", { exact: true }).click();
      await expect(plan.getByText("Step 1", { exact: true })).toBeVisible();
    };
    const check = async (done: number) => {
      await expect(chat.getByText(`Steps · ${done} of 4 done`)).toBeVisible();
      for (const surface of [chat, plan]) {
        await expect(surface.getByRole("img", { name: "Done", exact: true })).toHaveCount(done);
        await expect(surface.getByRole("img", { name: "To do" })).toHaveCount(4 - done);
      }
    };
    const error = chat.getByRole("button", { name: "Failed to update a task" });
    await page.goto(freshThreadPath("task-update"));
    await openPlan();
    await check(0);
    send({ type: "tool_started", ...update });
    await check(1);
    send({ type: "tool_result", ...failure });
    history.push({ kind: "tool", ...failure });
    await check(0);
    await error.click();
    await expect(chat.getByText(failure.result, { exact: true })).toBeVisible();

    await page.reload();
    await openPlan();
    await check(0);
    await error.click();
    await expect(chat.getByText(failure.result, { exact: true })).toBeVisible();
    send({ type: "tool_started", ...update });
    send({ type: "tool_result", ...success });
    history.push({ kind: "tool", ...success });
    await check(1);
    await page.reload();
    await openPlan();
    await check(1);
    await expect(error).toBeVisible();
    send({ type: "tool_result", ...list });
    await check(0);
  });
}

const completed = tasks.map(task => ({ ...task, status: "completed" }));
const create = { tool_name: "TaskCreate", arguments: { content: "Dispatch the memo" } };
const rejected = { ...create, result: "Cannot create step: task store is read-only.", is_error: true };
const prompt = { kind: "user", text: "Add the dispatch step." } as const;

function createSurfaces(page: Page) {
  const chat = page.getByTestId("chat-log");
  const plan = page.getByRole("region", { name: "Plan", exact: true });
  const open = async () => {
    await waitForConnected(page);
    await expect(chat.getByText(prompt.text)).toBeVisible();
    if (!await plan.isVisible()) await page.getByTitle("Plan", { exact: true }).click();
    await expect(plan).toBeVisible();
  };
  return { chat, plan, open };
}

for (const view of ["detailed", "simple"]) {
  for (const prior of [[], completed]) {
    test(`failed TaskCreate restores ${prior.length} steps across refresh and replay (${view})`, async ({ page }) => {
      const original = { ...list, result: prior };
      const history: HistoryEntry[] = [prompt, { kind: "tool", ...original }];
      const send = await planEvents(page, view, history);
      const { chat, plan, open } = createSurfaces(page);
      const confirmed = async () => {
        if (prior.length) await expect(plan.getByRole("img", { name: "Done", exact: true })).toHaveCount(4);
        else await expect(plan.getByText("No plan in this conversation yet.")).toBeVisible();
        await expect(chat.getByRole("button", { name: /4 steps done/ })).toHaveCount(prior.length ? 1 : 0);
        await expect(chat.getByText("Steps · 0 of 1 done")).toHaveCount(0);
        await expect(plan.getByText(create.arguments.content)).toHaveCount(0);
      };
      const error = chat.getByRole("button", { name: /Failed to create a task/ });
      const reveal = async () => {
        await error.press("Enter");
        await expect(chat.getByText(rejected.result, { exact: true })).toBeVisible();
      };
      await page.goto(freshThreadPath("plan-create-failure"));
      await open();
      await confirmed();
      send({ type: "tool_started", ...create });
      await expect(plan.getByText(create.arguments.content)).toBeVisible();
      await expect(chat.getByText("Steps · 0 of 1 done")).toBeVisible();
      send({ type: "tool_result", ...rejected });
      history.push({ kind: "tool", ...rejected });
      await confirmed();
      await reveal();
      send({ type: "tool_result", ...original });
      history.push({ kind: "tool", ...original });
      await confirmed();
      await expect(error).toHaveCount(1);
      await page.reload();
      await open();
      await confirmed();
      await reveal();
    });
  }
}

test("successful TaskCreate uses the server ID and empty TaskList keeps completed history", async ({ page }) => {
  const saved = { ...create, result: { id: "57", ...create.arguments, status: "pending" }, is_error: false };
  const history: HistoryEntry[] = [prompt, { kind: "tool", ...list, result: completed }];
  const send = await planEvents(page, "detailed", history);
  const { chat, plan, open } = createSurfaces(page);
  const summary = chat.getByRole("button", { name: /4 steps done/ });
  const check = async () => {
    await expect(summary).toHaveCount(1);
    for (const surface of [chat, plan]) await expect(surface.getByText(create.arguments.content, { exact: true })).toHaveCount(1);
  };
  await page.goto(freshThreadPath("plan-create-success"));
  await open();
  send({ type: "tool_started", ...create });
  send({ type: "tool_result", ...saved });
  history.push({ kind: "tool", ...saved });
  await check();
  await page.reload();
  await open();
  await check();
  const finish = { ...update, arguments: { ...update.arguments, task_id: saved.result.id }, result: { ...saved.result, status: "completed" }, is_error: false };
  send({ type: "tool_result", ...finish });
  await expect(plan.getByRole("img", { name: "Done", exact: true })).toHaveCount(1);
  const clear = { ...list, result: [] };
  send({ type: "tool_result", ...clear });
  history.push({ kind: "tool", ...finish }, { kind: "tool", ...clear });
  await expect(plan.getByText("No plan in this conversation yet.")).toBeVisible();
  await expect(summary).toHaveCount(1);
  await page.reload();
  await open();
  await expect(plan.getByText("No plan in this conversation yet.")).toBeVisible();
  await expect(summary).toHaveCount(1);
});
