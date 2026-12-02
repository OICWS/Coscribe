import { expect, test } from "@playwright/test";

// No model involved: a run's Overview draws how the run went on the
// workflow's canvas -- what ran, the arm a branch went past, where it failed
// and what it never reached.

test("a run's overview shows each step's state, and a step on it opens in the list", async ({ page }) => {
  const created = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "e2e workflow run canvas",
      kind: "manual",
      at: "",
      workflow: {
        steps: [
          {
            id: "list",
            kind: "tool",
            title: "List the workspace",
            tool: "list_files",
            args: { path: "." },
            save_as: "found",
          },
          {
            id: "seen",
            kind: "branch",
            title: "Did it count them?",
            condition: { left: { ref: "found.total_count" }, op: "ge", right: { value: 0 } },
            then: [],
            otherwise: [{ id: "never", kind: "tool", title: "List again", tool: "list_files", args: { path: "." } }],
          },
          // Fails whatever the workspace holds: CI's has over 200 files, so
          // the listing there is cut short.
          {
            id: "cut",
            kind: "check",
            title: "The count is negative",
            conditions: [{ left: { ref: "found.total_count" }, op: "lt", right: { value: 0 } }],
          },
          { id: "ok", kind: "approval", title: "Look it over", message: "Check the list." },
        ],
      },
    },
  });
  const task = await created.json();
  try {
    const started = await page.request.post(`/api/scheduled-tasks/${task.trigger_id}/run`, { data: {} });
    const run = (await started.json()).run;
    await page.goto(`/?thread=${run.thread_id}`);
    await expect(page.getByTestId("run-result")).toContainText("Stopped at");
    await page.getByRole("button", { name: "Detailed", exact: true }).click();
    await expect(page.getByTestId("run-banner")).toContainText("Failed");

    await page.getByRole("button", { name: "Overview" }).click();
    const canvas = page.getByTestId("workflow-canvas");
    const node = (id: string) => canvas.locator(`[data-canvas-step="${id}"]`);
    await expect(node("list")).toHaveAttribute("data-run-status", "done");
    await expect(node("seen")).toContainText("Took Then");
    await expect(node("never")).toHaveAttribute("data-run-status", "not_taken");
    await expect(node("never")).toContainText("Not taken");
    await expect(node("cut")).toHaveAttribute("data-run-status", "failed");
    await expect(node("cut")).toContainText("Failed here");
    await expect(node("ok")).toHaveAttribute("data-run-status", "not_reached");

    await node("cut").click();
    await expect(page.getByRole("button", { name: "Steps" })).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator('[data-run-step="cut"]')).toBeInViewport();
  } finally {
    await page.request.delete(`/api/scheduled-tasks/${task.trigger_id}`);
  }
});

test("Files opens on This run and can preview the recorded output", async ({ page }) => {
  const name = `run-report-${Math.random().toString(36).slice(2, 8)}.md`;
  await page.goto("/");
  const task = await page.evaluate(async (path) => {
    const response = await fetch("/api/scheduled-tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "Run Files preview", kind: "manual", at: "",
        workflow: { steps: [{
          id: "report", kind: "tool", title: "Write the report", tool: "write_file",
          args: { path, content: "# Scheduled report" },
        }] },
      }),
    });
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }, name);
  try {
    const run = await page.evaluate(async (id) => {
      const response = await fetch(`/api/scheduled-tasks/${id}/run`, { method: "POST" });
      if (!response.ok) throw new Error(await response.text());
      return (await response.json()).run;
    }, task.trigger_id);
    await page.goto(`/?thread=${run.thread_id}`);
    await expect(page.getByTestId("run-result")).toBeVisible();
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    const scope = panel.getByLabel("File scope");
    await expect(scope.locator("option:checked")).toHaveText("This run");
    await panel.getByRole("button", { name: new RegExp(`${name}.*Created`) }).click();
    await expect(panel.getByRole("heading", { name: "Scheduled report" })).toBeVisible();
    await scope.selectOption("workspace");
    await expect(scope.locator("option:checked")).toHaveText("Whole workspace");
  } finally {
    await page.evaluate(async (id) => fetch(`/api/scheduled-tasks/${id}`, { method: "DELETE" }), task.trigger_id);
  }
});
