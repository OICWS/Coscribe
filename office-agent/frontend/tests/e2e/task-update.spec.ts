import { expect, test } from "@playwright/test";
import type { HistoryEntry, WsServerEvent } from "../../src/types/wire";
import { freshThreadPath, waitForConnected } from "./helpers";

const tasks = [1, 2, 3, 4].map(id => ({ id: String(id), content: `Step ${id}`, status: "pending" }));
const list = { tool_name: "TaskList", arguments: {}, result: tasks, is_error: false };
const update = { tool_name: "TaskUpdate", arguments: { task_id: "1", status: "completed" } };
const failure = { ...update, result: "Could not save Step 1: the task store is read-only.", is_error: true };
const success = { ...update, result: { ...tasks[0], status: "completed" }, is_error: false };

for (const view of ["detailed", "simple"]) {
  test(`failed TaskUpdate restores the four steps in chat and Plan (${view})`, async ({ page }) => {
    let send!: (event: WsServerEvent) => void;
    const history: HistoryEntry[] = [{ kind: "user", text: "Check the four steps." }, { kind: "tool", ...list }];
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
