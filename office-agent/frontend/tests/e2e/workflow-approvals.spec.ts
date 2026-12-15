import { expect, test } from "@playwright/test";

test("the rule on a scheduled agent request stays with the action in both details views", async ({ page }) => {
  const created = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "Weekly sales review",
      kind: "manual",
      at: "",
      workflow: {
        version: 2,
        steps: [{
          id: "summary",
          kind: "agent",
          title: "Review the weekly figures",
          goal: '[[stub-tool Write {"path":"summary.md","content":"Sales summary"}]] [[stub-say Reviewed the figures. No file was written.]]',
          tools: ["Read"],
        }],
      },
    },
  });
  const task = await created.json();
  try {
    const started = await page.request.post(`/api/scheduled-tasks/${task.trigger_id}/run`, { data: {} });
    const { run } = await started.json();
    await page.goto(`/?thread=${run.thread_id}`);
    const reason = "Tool outside the step’s list";
    await expect(page.getByTestId("agent-call-request").first()).toContainText(reason);
    await page.getByRole("button", { name: "Don’t allow" }).first().click();
    await expect(page.getByTestId("run-result")).toContainText("Done");
    const details = page.getByTestId("run-details");
    await details.locator("summary").click();
    await page.getByTitle("Show task details").click();
    const panel = page.getByRole("region", { name: "Task details", exact: true });
    for (const view of [details, panel]) {
      const row = view.getByRole("list", { name: "Approval history" }).getByRole("listitem");
      await expect(row).toContainText(reason);
      await expect(row).toContainText("Declined");
    }
  } finally {
    await page.request.delete(`/api/scheduled-tasks/${task.trigger_id}`);
  }
});
