import { expect, test, type APIRequestContext } from "@playwright/test";
import { pickOption } from "./helpers";

// No model involved: from the simple view a person changes a step's fixed values and an input's
// usual value without the full editor (decision 0031), and many paths stack instead of running
// off the page.

async function savedWorkflow(request: APIRequestContext, id: string) {
  const tasks = await (await request.get("/api/scheduled-tasks")).json();
  return tasks.find((t: { trigger_id: string }) => t.trigger_id === id).workflow;
}

test("a step's values and an input's usual value change from the simple view", async ({ page }) => {
  const read = (id: string, path: string) => ({
    id,
    kind: "tool",
    title: `Fill the ${id} template`,
    tool: "read_file",
    args: { path },
    save_as: "text",
  });
  const created = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "e2e quick edit",
      kind: "manual",
      at: "",
      workflow: {
        inputs: [
          { name: "month", label: "Month to report on", type: "date", default: "last_month_start" },
          { name: "dept", label: "Department", type: "choice", options: ["Sales", "Finance", "Ops"], default: "Sales" },
        ],
        steps: [
          {
            id: "pick",
            kind: "choice",
            title: "Use the department's template",
            value: "dept",
            cases: [
              { is: "Sales", steps: [read("sales", "sales.md")] },
              { is: "Finance", steps: [read("finance", "finance.md")] },
              { is: "Marketing", steps: [read("marketing", "marketing.md")] },
            ],
            otherwise: [read("other", "other.md")],
          },
        ],
      },
    },
  });
  const task = await created.json();
  expect(task.trigger_id, JSON.stringify(task)).toBeTruthy();
  try {
    await page.goto(`/?view=scheduled&task=${task.trigger_id}`);
    const simple = page.getByTestId("task-simple-view");
    await expect(page.locator('[data-plain-step="pick"]')).toContainText("Depending on Department");
    await expect(simple).toContainText("usually First day of last month");

    await page.locator('[data-plain-step="pick"]').click();
    const sheet = page.getByRole("complementary", { name: "Change this step" });
    await expect(sheet.getByLabel("Path 2, when “Department” is")).toHaveValue("Finance");
    await sheet.getByLabel("Path 3, when “Department” is").fill("Ops");
    await sheet.getByRole("button", { name: "Save" }).click();
    await expect(sheet).toHaveCount(0);
    await expect
      .poll(async () => (await savedWorkflow(page.request, task.trigger_id)).steps[0].cases[2].is)
      .toBe("Ops");

    await simple.getByRole("button", { name: "Change" }).nth(1).click();
    const input = page.getByRole("complementary", { name: "Change what it asks for" });
    await pickOption(input.getByLabel("Usually"), "Finance");
    await input.getByRole("button", { name: "Save" }).click();
    await expect(input).toHaveCount(0);
    await expect(simple).toContainText("usually Finance");
    await expect
      .poll(async () => (await savedWorkflow(page.request, task.trigger_id)).inputs[1].default)
      .toBe("Finance");
  } finally {
    await page.request.delete(`/api/scheduled-tasks/${task.trigger_id}`);
  }
});

test("a long Run now form keeps its buttons in reach, and Tab leaves an open menu for the next field", async ({ page }) => {
  await page.setViewportSize({ width: 1200, height: 700 });
  const text = (name: string, label: string) => ({ name, label, type: "text", default: "x" });
  const made = await page.request.post("/api/scheduled-tasks", {
    data: {
      name: "e2e long form",
      kind: "manual",
      at: "",
      workflow: {
        inputs: [
          text("team", "Team"),
          { name: "shift", label: "Shift", type: "choice", options: ["Day", "Night"], default: "  nIgHt " },
          text("recipient", "Recipient"),
          ...Array.from({ length: 11 }, (_, i) => text(`extra_${i}`, `Extra ${i}`)),
        ],
        steps: [{ id: "read", kind: "tool", title: "Read a file", tool: "read_file", args: { path: "a.md" }, save_as: "text" }],
      },
    },
  });
  const task = await made.json();
  expect(task.trigger_id, JSON.stringify(task)).toBeTruthy();
  try {
    await page.goto(`/?view=scheduled&task=${task.trigger_id}`);
    await page.getByRole("button", { name: /Run now/ }).click();
    const form = page.getByRole("dialog", { name: "Run e2e long form" });
    const run = form.getByRole("button", { name: "Run", exact: true });
    const cancel = form.getByRole("button", { name: "Cancel" });
    for (const part of [form.getByRole("heading"), run, cancel]) await expect(part).toBeInViewport({ ratio: 1 });
    const last = form.getByRole("textbox", { name: "Extra 10" });
    await expect(last).not.toBeInViewport();
    await form.getByRole("textbox", { name: "Team" }).hover();
    await page.mouse.wheel(0, 2400);
    await expect(last).toBeInViewport({ ratio: 1 });
    await expect(run).toBeInViewport({ ratio: 1 });
    await page.mouse.wheel(0, -2400);

    const shift = form.getByRole("button", { name: "Shift" });
    await expect(shift).toHaveText("Night");
    await form.getByRole("textbox", { name: "Team" }).fill("New team draft");
    await shift.click();
    await expect(page.getByRole("menu", { name: "Shift" })).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("menu", { name: "Shift" })).toHaveCount(0);
    await expect(form.getByRole("textbox", { name: "Recipient" })).toBeFocused();
    await shift.click();
    await page.keyboard.press("Shift+Tab");
    await expect(form.getByRole("textbox", { name: "Team" })).toBeFocused();
    await expect(form.getByRole("textbox", { name: "Team" })).toHaveValue("New team draft");
    await cancel.click();
    await expect(form).toHaveCount(0);
  } finally {
    await page.request.delete(`/api/scheduled-tasks/${task.trigger_id}`);
  }
});
