import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test("a send dropped before reaching the real server restores its text and file", async ({ page }) => {
  let sent = 0;
  await page.routeWebSocket(/\/ws\//, ws => {
    const server = ws.connectToServer();
    ws.onMessage(message => {
      const frame = JSON.parse(String(message));
      if (frame.type === "user_message") {
        sent++;
        if (sent === 1) {
          // No transport write to the server. The new socket receives real history.
          void ws.close();
          void server.close();
          return;
        }
      }
      server.send(message);
    });
  });
  await page.goto(freshThreadPath("cut-before-save"));
  await waitForConnected(page);
  await page.locator("input[type=file]").setInputFiles({
    name: "reconnect.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("synthetic attachment"),
  });
  await expect(page.getByRole("button", { name: /^Remove reconnect/ })).toBeVisible();
  await page.locator("textarea").fill("Keep my draft");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator("textarea")).toHaveValue("Keep my draft");
  await expect(page.getByRole("button", { name: /^Remove reconnect/ })).toBeVisible();
  await expect(page.getByText(/Delivery could not be confirmed/)).toBeVisible();
  expect(sent).toBe(1);
});

test("missing request status never decides an uncertain send was unsaved", async ({ page }) => {
  let sent = false;
  let releaseStatus: (() => void) | undefined;
  await page.routeWebSocket(/\/ws\//, ws => {
    const server = ws.connectToServer();
    ws.onMessage(message => {
      if (!sent && JSON.parse(String(message)).type === "user_message") {
        sent = true;
        void ws.close();
        void server.close();
        return;
      }
      server.send(message);
    });
    server.onMessage(message => {
      const frame = JSON.parse(String(message));
      if (sent && !releaseStatus && frame.type === "history") {
        // Deliver the history, but withhold its request-status proof until
        // the test explicitly supplies the server's authoritative snapshot.
        const { saved_requests, pending_requests, ...withoutStatus } = frame;
        releaseStatus = () => ws.send(message);
        ws.send(JSON.stringify(withoutStatus));
        return;
      }
      ws.send(message);
    });
  });
  await page.goto(freshThreadPath("missing-send-status"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Wait for receipt proof");
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => Boolean(releaseStatus)).toBe(true);
  await expect(page.getByTestId("chat-log").getByText("Wait for receipt proof")).toHaveCount(0);
  await expect(page.locator("textarea")).toHaveValue("");
  await expect(page.getByText(/Delivery could not be confirmed/)).toHaveCount(0);
  releaseStatus!();
  await expect(page.locator("textarea")).toHaveValue("Wait for receipt proof");
  await expect(page.getByText(/Delivery could not be confirmed/)).toBeVisible();
});

test("an older turn's completion cannot discard the next unconfirmed draft", async ({ page }) => {
  let sent = 0;
  let previousCompletion: string | Buffer | undefined;
  await page.routeWebSocket(/\/ws\//, ws => {
    const server = ws.connectToServer();
    server.onMessage(message => {
      if (sent === 1 && JSON.parse(String(message)).type === "tasks_changed") {
        previousCompletion = message;
        return;
      }
      ws.send(message);
    });
    ws.onMessage(message => {
      if (JSON.parse(String(message)).type === "user_message") {
        sent++;
        if (sent === 2) {
          // The first reply is displayed, but its final task event arrives
          // after the next send was submitted. Only the second frame is lost.
          ws.send(previousCompletion!);
          void ws.close();
          void server.close();
          return;
        }
      }
      server.send(message);
    });
  });
  await page.goto(freshThreadPath("old-completion-new-draft"));
  await waitForConnected(page);
  await page.locator("textarea").fill("[[stub-say First answer]]");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("chat-log").getByText("First answer", { exact: true })).toBeVisible();
  await expect.poll(() => Boolean(previousCompletion)).toBe(true);
  await page.locator("input[type=file]").setInputFiles({
    name: "second-draft.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("synthetic attachment for the second draft"),
  });
  await expect(page.getByRole("button", { name: /^Remove second-draft/ })).toBeVisible();
  await page.locator("textarea").fill("Keep the second draft");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator("textarea")).toHaveValue("Keep the second draft");
  await expect(page.getByRole("button", { name: /^Remove second-draft/ })).toHaveCount(1);
  await expect(page.getByText(/Delivery could not be confirmed/)).toBeVisible();
  await expect(page.getByTestId("chat-log").getByText("Keep the second draft")).toHaveCount(0);
  expect(sent).toBe(2);
});

test("an acknowledged deliberate Stop before save does not become a delivery warning", async ({ page }) => {
  let requestId: string | undefined;
  let stopped = false;
  let rejoined = false;
  await page.routeWebSocket(/\/ws\//, ws => {
    const server = ws.connectToServer();
    server.onMessage(message => {
      const frame = JSON.parse(String(message));
      if (stopped && frame.type === "history") rejoined = true;
      ws.send(message);
    });
    ws.onMessage(message => {
      const frame = JSON.parse(String(message));
      if (frame.type === "user_message") {
        requestId = frame.request_id;
        // Mirror the verified before-save Stop path at the UI wire boundary.
        return;
      }
      if (frame.type === "stop" && requestId) {
        ws.send(JSON.stringify({ type: "agent_message", text: "[stopped]" }));
        ws.send(JSON.stringify({ type: "tasks_changed", stopped_request_id: requestId }));
        stopped = true;
        void ws.close();
        void server.close();
        return;
      }
      server.send(message);
    });
  });
  await page.goto(freshThreadPath("stopped-send-is-not-lost"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Deliberately stop this draft");
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => Boolean(requestId)).toBe(true);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await expect.poll(() => rejoined).toBe(true);
  await expect(page.getByTestId("chat-log").getByText("Deliberately stop this draft")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
  await expect(page.locator("textarea")).toHaveValue("");
  await expect(page.getByText(/Delivery could not be confirmed/)).toHaveCount(0);
});
