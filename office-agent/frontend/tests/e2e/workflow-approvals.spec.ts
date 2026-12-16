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

test("an explicit saved step permission can be reviewed and removed", async ({ page }) => {
  const created = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "Weekly sales review", kind: "manual", at: "",
      workflow: {
        version: 2,
        steps: [{
          id: "summary", kind: "agent", title: "Write the weekly summary",
          goal: '[[stub-tool Write {"path":"summary.txt","content":"Sales summary"}]] [[stub-say Done.]]',
          tools: ["Read"],
        }],
      },
    },
  });
  const task = await created.json();
  const base = `/api/scheduled-tasks/${task.trigger_id}`;
  try {
    await page.goto(`/?view=scheduled&task=${task.trigger_id}`);
    await page.getByRole("tab", { name: "Settings" }).click();
    const card = page.getByRole("region", { name: "Future runs" });
    await card.getByLabel("Report in this workspace").fill("summary.txt");
    await card.getByRole("switch", { name: "Allow replacing this file" }).click();
    await expect(card.getByRole("switch", { name: "Allow replacing this file" })).toHaveAttribute("aria-checked", "true");
    await card.getByText("Review permission").click();
    await expect(card).toContainText("summary.txt");
    await card.getByText("Save workflow permission").click();
    await expect(card.getByText("Remove permission")).toBeVisible();
    const started = await page.request.post(base + "/run", { data: {} });
    const { run } = await started.json();
    await expect.poll(async () => {
      const tasks = await (await page.request.get("/api/scheduled-tasks")).json();
      const saved = tasks.find((item: { trigger_id: string }) => item.trigger_id === task.trigger_id);
      return saved.runs.find((item: { run_id: string }) => item.run_id === run.run_id)?.status;
    }).toBe("completed");
    await page.reload();
    await page.getByRole("tab", { name: "Settings" }).click();
    await card.getByText("Remove permission").click();
    await expect(card.getByText("Review permission")).toBeVisible();
    expect((await (await page.request.get(base + "/reach")).json()).step_write).toBeUndefined();
  } finally {
    await page.request.delete(base);
  }
});

test("a step allowed to write text can still request a Word report grant", async ({ page }) => {
  const created = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "Weekly report", kind: "manual", at: "",
      workflow: {
        version: 2,
        steps: [{
          id: "summary", kind: "agent", title: "Write the report",
          goal: "Prepare a Word report", tools: ["Read", "Write"],
        }],
      },
    },
  });
  const task = await created.json();
  const base = `/api/scheduled-tasks/${task.trigger_id}`;
  try {
    await page.goto(`/?view=scheduled&task=${task.trigger_id}`);
    await page.getByRole("tab", { name: "Settings" }).click();
    const card = page.getByRole("region", { name: "Future runs" });
    const report = card.getByLabel("Report in this workspace");
    await report.fill("summary.txt");
    await expect(card.getByText("Review permission")).toBeDisabled();
    await report.fill("summary.docx");
    await card.getByLabel("Workflow step").click();
    await page.getByRole("menuitemradio", { name: "Write the report" }).click();
    await card.getByText("Review permission").click();
    await card.getByText("Save workflow permission").click();
    await expect(card.getByText("Remove permission")).toBeVisible();
    expect((await (await page.request.get(base + "/reach")).json()).step_write.step).toBe("summary");
  } finally {
    await page.request.delete(base);
  }
});
