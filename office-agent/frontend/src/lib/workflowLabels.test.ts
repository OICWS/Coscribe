import { setLocale } from "./i18n";
import { describe, expect, it } from "vitest";
import type { Workflow, WorkflowStep } from "../types/workflow";
import { agentUsage, KIND_LABEL, summarizeOutput, neededAutonomy, shortPlace } from "./workflowLabels";

const tool: WorkflowStep = {
  id: "a",
  kind: "tool",
  title: "Read",
  tool: "Read",
  args: {},
  save_as: null,
  irreversible: false,
};
const agent = (autonomy: "bounded" | "high" | "full"): WorkflowStep => ({
  id: `g-${autonomy}`,
  kind: "agent",
  title: "Do it",
  autonomy,
  goal: "",
  tools: [],
  folders: [],
  sites: [],
  fields: [],
  max_steps: 10,
  model: null,
  save_as: null,
  trusted_input: false,
  irreversible: false,
});
const workflow = (steps: WorkflowStep[]): Workflow => ({
  version: 2,
  inputs: [],
  steps,
});

describe("neededAutonomy", () => {
  it("is Fixed without agent steps, and as high as the most open agent step", () => {
    expect(neededAutonomy(workflow([]))).toBe("fixed");
    expect(neededAutonomy(workflow([tool]))).toBe("fixed");
    expect(neededAutonomy(workflow([tool, agent("bounded")]))).toBe("proactive");
    expect(neededAutonomy(workflow([agent("bounded"), agent("full")]))).toBe("autonomous");
  });

  it("counts a step inside a loop", () => {
    const loop: WorkflowStep = {
      id: "l",
      kind: "loop",
      title: "Each",
      over: "rows",
      item: "row",
      steps: [agent("high")],
      collect: null,
      save_as: null,
      max_items: 10,
    };
    expect(neededAutonomy(workflow([loop]))).toBe("proactive");
  });
});

describe("shortPlace", () => {
  it("keeps the site and the page of an address", () => {
    expect(shortPlace("https://sales.example.com/daily?day={{day}}")).toBe("sales.example.com/daily");
    expect(shortPlace("https://www.example.com/a/b/report.html#top")).toBe("example.com/…/report.html");
    expect(shortPlace("https://example.com")).toBe("example.com");
  });

  it("keeps the file and its folder of a long path", () => {
    expect(shortPlace("C:\\Users\\Allen\\Documents\\Invoices\\march.xlsx")).toBe("…\\Invoices\\march.xlsx");
    expect(shortPlace("Reports/2026/Sales/{{month}}.txt")).toBe("…/Sales/{{month}}.txt");
    expect(shortPlace("Support/open tickets.csv")).toBe("Support/open tickets.csv");
  });

  it("leaves other text whole", () => {
    expect(shortPlace("approve and/or send the reply")).toBe("approve and/or send the reply");
    expect(shortPlace("{{summary.text}}")).toBe("{{summary.text}}");
  });
});

describe("agentUsage", () => {
  it("says how many calls a step made, and the sub-agents it started", () => {
    expect(agentUsage({ tool_calls: 0 })).toBe("Used no tools");
    expect(agentUsage({ tool_calls: 1 })).toBe("1 tool call");
    expect(agentUsage({ tool_calls: 5, sub_agents: 2 })).toBe("5 tool calls, with 2 sub-agents");
    expect(agentUsage({ tool_calls: 3, sub_agents: 1 })).toBe("3 tool calls, with 1 sub-agent");
  });
});

it("resolves step labels and results in the current language", () => {
  expect(KIND_LABEL.agent).toBe("Agent");
  try {
    setLocale("zh-CN");
    expect(KIND_LABEL.agent).toBe("助手");
    expect(KIND_LABEL.run_task).toBe("任务");
    expect(summarizeOutput([1, 2])).toBe("2 条结果");
  } finally {
    setLocale("en");
  }
  expect(summarizeOutput([1])).toBe("1 result");
});
