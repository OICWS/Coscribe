import { setLocale } from "./i18n";
import { describe, expect, it } from "vitest";
import type { LogItem } from "../state/reducer";
import type { Workflow } from "../types/workflow";
import {
  activityOf,
  blockedWriteOf,
  groupHasPendingApproval,
  groupToolRuns,
  groupTurns,
  isFailure,
  isRunning,
  currentWorkflowDrafts,
  draftsInTheWorks,
  summarizeGroupParts,
  summarizeItem,
  workflowTests,
  type ToolRunGroup,
} from "./transcriptGrouping";

type Of<K extends LogItem["kind"]> = Extract<LogItem, { kind: K }>;

let seq = 0;
const nextId = () => `t${++seq}`;

function user(text = "hi", turnIndex = 0): Of<"user"> {
  return { id: nextId(), kind: "user", text, turnIndex };
}
function agent(text = "ok", streaming = false): Of<"agent"> {
  return { id: nextId(), kind: "agent", text, streaming };
}
function system(text = "note"): Of<"system"> {
  return { id: nextId(), kind: "system", text };
}
function tool(toolName: string, rest: Partial<Omit<Of<"tool">, "kind" | "toolName">> = {}): Of<"tool"> {
  return { id: nextId(), kind: "tool", toolName, arguments: {}, ...rest };
}
function approval(
  toolName: string,
  status: Of<"approval">["status"],
  rest: Partial<Omit<Of<"approval">, "kind" | "toolName" | "status">> = {},
): Of<"approval"> {
  return { id: nextId(), kind: "approval", toolName, arguments: {}, status, ...rest };
}

const workflow: Workflow = { version: 1, inputs: [], steps: [] };

function draftResult(extra: Record<string, unknown> = {}) {
  return { status: "drafted", workflow, ...extra };
}

describe("groupTurns", () => {
  it("returns no turns for an empty log", () => {
    expect(groupTurns([])).toEqual([]);
  });

  it("starts a turn at each user message and keeps everything until the next one", () => {
    const u1 = user("one", 0);
    const a1 = agent("first");
    const t1 = tool("Read");
    const u2 = user("two", 1);
    const a2 = agent("second");
    const turns = groupTurns([u1, t1, a1, u2, a2]);
    expect(turns.map((t) => t.id)).toEqual([`turn-${u1.id}`, `turn-${u2.id}`]);
    expect(turns[0].items).toEqual([u1, t1, a1]);
    expect(turns[0].userItem).toBe(u1);
    expect(turns[1].items).toEqual([u2, a2]);
    expect(turns[1].userItem).toBe(u2);
  });

  it("takes the last agent message as the turn's final reply", () => {
    const first = agent("draft");
    const last = agent("final");
    const [turn] = groupTurns([user(), first, tool("Read"), last]);
    expect(turn.finalAgentItem).toBe(last);
  });

  it("has no final reply while the turn has produced none", () => {
    const [turn] = groupTurns([user(), tool("Read")]);
    expect(turn.finalAgentItem).toBeNull();
  });

  it("flags a turn that holds a pending approval, not an answered one", () => {
    const [pending] = groupTurns([user(), approval("Write", "pending")]);
    const [approved] = groupTurns([user(), approval("Write", "approved")]);
    const [denied] = groupTurns([user(), approval("Write", "denied")]);
    expect(pending.hasPendingApproval).toBe(true);
    expect(approved.hasPendingApproval).toBe(false);
    expect(denied.hasPendingApproval).toBe(false);
  });

  it("scopes a pending approval to its own turn", () => {
    const turns = groupTurns([user("a", 0), approval("Write", "pending"), user("b", 1), agent()]);
    expect(turns.map((t) => t.hasPendingApproval)).toEqual([true, false]);
  });

  it("puts items before the first user message in a lead turn with no user item", () => {
    const note = system("Compacted");
    const u = user();
    const turns = groupTurns([note, u]);
    expect(turns).toHaveLength(2);
    expect(turns[0].id).toBe(`turn-lead-${note.id}`);
    expect(turns[0].userItem).toBeNull();
    expect(turns[0].items).toEqual([note]);
    expect(turns[1].userItem).toBe(u);
  });
});

describe("groupToolRuns", () => {
  it("passes user, agent and system items through untouched", () => {
    const items = [user(), agent(), system()];
    expect(groupToolRuns(items)).toEqual(items);
  });

  it("wraps even a single tool call in a run", () => {
    const t = tool("Read");
    const [entry] = groupToolRuns([t]);
    expect(entry).toEqual({ kind: "tool_run", id: `run-${t.id}`, items: [t] });
  });

  it("merges consecutive tool and approval items into one run", () => {
    const t1 = tool("Read");
    const ap = approval("Write", "approved");
    const t2 = tool("Glob");
    const entries = groupToolRuns([t1, ap, t2]);
    expect(entries).toHaveLength(1);
    expect(entries[0]).toMatchObject({ kind: "tool_run", id: `run-${t1.id}`, items: [t1, ap, t2] });
  });

  it("splits runs at a message between them", () => {
    const t1 = tool("Read");
    const a = agent();
    const t2 = tool("Glob");
    const entries = groupToolRuns([t1, a, t2]);
    expect(entries.map((e) => e.kind)).toEqual(["tool_run", "agent", "tool_run"]);
  });

  it("shows a finished draft_workflow call as a draft card and ends the run around it", () => {
    const before = tool("Read");
    const drafted = tool("DraftWorkflow", { result: draftResult({ name: "Weekly report" }) });
    const after = tool("Glob");
    const entries = groupToolRuns([before, drafted, after]);
    expect(entries.map((e) => e.kind)).toEqual(["tool_run", "workflow_draft", "tool_run"]);
    expect(entries[1]).toMatchObject({ kind: "workflow_draft", id: drafted.id, name: "Weekly report" });
  });

  it("keeps a draft_workflow call that has no result yet as an ordinary tool", () => {
    const entries = groupToolRuns([tool("DraftWorkflow")]);
    expect(entries.map((e) => e.kind)).toEqual(["tool_run"]);
  });

  it("keeps a draft_workflow call whose result is not a drafted workflow as an ordinary tool", () => {
    const failed = tool("DraftWorkflow", { result: { status: "invalid", workflow } });
    const noWorkflow = tool("DraftWorkflow", { result: { status: "drafted" } });
    const nullWorkflow = tool("DraftWorkflow", { result: { status: "drafted", workflow: null } });
    for (const t of [failed, noWorkflow, nullWorkflow]) {
      expect(groupToolRuns([t]).map((e) => e.kind)).toEqual(["tool_run"]);
    }
  });

  it("reads the draft out of a JSON string result, with defaults for missing fields", () => {
    const t = tool("ReviseWorkflow", { result: JSON.stringify(draftResult()) });
    const [entry] = groupToolRuns([t]);
    expect(entry).toEqual({
      kind: "workflow_draft",
      id: t.id,
      name: "Untitled workflow",
      workflow,
      notes: [],
      environment: null,
      triggerId: null,
      changes: [],
      draftId: null,
    });
  });

  it("carries every field of a full draft onto the card", () => {
    const t = tool("ReviseWorkflow", {
      result: draftResult({
        name: "Nightly sync",
        notes: ["a", 2],
        environment: "env_reports",
        trigger_id: "trg-1",
        changes: ["moved to 9:00"],
        draft_id: "d-1",
      }),
    });
    const [entry] = groupToolRuns([t]);
    expect(entry).toMatchObject({
      name: "Nightly sync",
      notes: ["a", "2"],
      environment: "env_reports",
      triggerId: "trg-1",
      changes: ["moved to 9:00"],
      draftId: "d-1",
    });
  });

  it("does not turn an approval item into a draft card", () => {
    const ap = approval("DraftWorkflow", "approved", { result: draftResult() });
    expect(groupToolRuns([ap]).map((e) => e.kind)).toEqual(["tool_run"]);
  });

  it("shows an offered connector as a card and leaves any other answer a tool call", () => {
    const offer = { status: "offered", name: "notion", title: "Notion", description: "Pages.", state: "signed_out", why: "To read it.", tool_count: 4 };
    const offered = tool("OfferConnector", { result: JSON.stringify(offer) });
    const refused = tool("OfferConnector", { result: { status: "declined", error: "no" } });
    const entries = groupToolRuns([tool("FindConnector"), offered, refused]);
    expect(entries.map((e) => e.kind)).toEqual(["tool_run", "connector_offer", "tool_run"]);
    expect(entries[1]).toEqual({
      kind: "connector_offer",
      id: offered.id,
      name: "notion",
      title: "Notion",
      description: "Pages.",
      why: "To read it.",
      state: "signed_out",
      toolCount: 4,
    });
  });
});

describe("groupHasPendingApproval", () => {
  const run = (...items: ToolRunGroup["items"]): ToolRunGroup => ({ kind: "tool_run", id: "r", items });

  it("is true when any approval in the run is pending", () => {
    expect(groupHasPendingApproval(run(tool("Read"), approval("Write", "pending")))).toBe(true);
  });

  it("is false for answered approvals and plain tool calls", () => {
    expect(groupHasPendingApproval(run(tool("Read"), approval("Write", "approved")))).toBe(false);
    expect(groupHasPendingApproval(run(approval("Write", "denied")))).toBe(false);
  });
});

describe("isFailure", () => {
  it("is true only when the call explicitly errored", () => {
    expect(isFailure(tool("Read", { result: "x", isError: true }))).toBe(true);
    expect(isFailure(tool("Read", { result: "x", isError: false }))).toBe(false);
    expect(isFailure(tool("Read"))).toBe(false);
  });

  it("applies to approvals too", () => {
    expect(isFailure(approval("Write", "approved", { isError: true }))).toBe(true);
    expect(isFailure(approval("Write", "denied"))).toBe(false);
  });
});

describe("isRunning", () => {
  it("is false when no turn is live", () => {
    expect(isRunning(tool("Read"), false)).toBe(false);
  });

  it("is true for a tool call without a result in a live turn", () => {
    expect(isRunning(tool("Read"), true)).toBe(true);
  });

  it("is false once a result or an error has arrived", () => {
    expect(isRunning(tool("Read", { result: "done" }), true)).toBe(false);
    expect(isRunning(tool("Read", { isError: true }), true)).toBe(false);
  });

  it("runs an approval only after it is approved, never while pending or denied", () => {
    expect(isRunning(approval("Write", "approved"), true)).toBe(true);
    expect(isRunning(approval("Write", "pending"), true)).toBe(false);
    expect(isRunning(approval("Write", "denied"), true)).toBe(false);
  });

  it("is false for an approved call that already has a result", () => {
    expect(isRunning(approval("Write", "approved", { result: "ok" }), true)).toBe(false);
  });
});

describe("blockedWriteOf", () => {
  it("is null before the call has a result", () => {
    expect(blockedWriteOf(tool("RunPython"))).toBeNull();
  });

  it("reads the blocked path and folder from an object result", () => {
    const t = tool("RunPython", { result: { blocked_write: "D:\\x\\a.txt", blocked_folder: "D:\\x" } });
    expect(blockedWriteOf(t)).toEqual({ path: "D:\\x\\a.txt", folder: "D:\\x" });
  });

  it("reads a JSON string result", () => {
    const t = tool("RunPython", { result: JSON.stringify({ blocked_write: "/a/b" }) });
    expect(blockedWriteOf(t)).toEqual({ path: "/a/b", folder: null });
  });

  it("has no folder to offer when blocked_folder is not a string", () => {
    const t = tool("RunPython", { result: { blocked_write: "/a/b", blocked_folder: null } });
    expect(blockedWriteOf(t)).toEqual({ path: "/a/b", folder: null });
  });

  it("is null for results that are not a blocked write", () => {
    expect(blockedWriteOf(tool("x", { result: "not json" }))).toBeNull();
    expect(blockedWriteOf(tool("x", { result: 42 }))).toBeNull();
    expect(blockedWriteOf(tool("x", { result: null }))).toBeNull();
    expect(blockedWriteOf(tool("x", { result: { blocked_write: 5 } }))).toBeNull();
    expect(blockedWriteOf(tool("x", { result: { ok: true } }))).toBeNull();
  });
});

describe("workflowTests", () => {
  const testCall = (draftId: unknown, rest: Partial<Omit<Of<"tool">, "kind" | "toolName">> = {}) =>
    tool("TestWorkflow", { arguments: { draft_id: draftId }, ...rest });
  const passed = {
    status: "passed",
    seconds: 1.5,
    steps: [{ id: "s1", title: "Step", status: "done", seconds: 1, output: null, error: null }],
    failed_step: null,
    error: null,
  };

  it("ignores other tools and calls without a draft id", () => {
    const tests = workflowTests([tool("Read"), testCall(undefined), testCall("")], true);
    expect(tests.size).toBe(0);
  });

  it("marks a call with no result as running while its turn is in flight", () => {
    const items = [user(), testCall("d1")];
    expect(workflowTests(items, true).get("d1")).toEqual({ result: null, running: true, toolCallId: items[1].id });
  });

  it("does not leave a call running when no turn is in flight (Stop cancels without a result)", () => {
    const items = [user(), testCall("d1")];
    expect(workflowTests(items, false).get("d1")).toEqual({ result: null, running: false, toolCallId: items[1].id });
  });

  it("does not call a test from an earlier turn running", () => {
    const items = [user("a", 0), testCall("d1"), user("b", 1)];
    expect(workflowTests(items, true).get("d1")).toEqual({ result: null, running: false, toolCallId: items[1].id });
  });

  it("runs an approval-gated test only once it is approved", () => {
    const gated = (status: Of<"approval">["status"]) =>
      approval("TestWorkflow", status, { arguments: { draft_id: "d1" } });
    expect(workflowTests([user(), gated("approved")], true).get("d1")?.running).toBe(true);
    expect(workflowTests([user(), gated("pending")], true).get("d1")?.running).toBe(false);
    expect(workflowTests([user(), gated("denied")], true).get("d1")?.running).toBe(false);
  });

  it("returns a finished result with files defaulted to an empty list", () => {
    const tests = workflowTests([user(), testCall("d1", { result: passed })], true);
    const entry = tests.get("d1");
    expect(entry?.running).toBe(false);
    expect(entry?.result).toMatchObject({ status: "passed", seconds: 1.5, files: [] });
    expect(entry?.result?.steps).toHaveLength(1);
  });

  it("keeps files the result already carries", () => {
    const files = [{ path: "out.xlsx", size: 10 }];
    const tests = workflowTests([testCall("d1", { result: { ...passed, files } })], false);
    expect(tests.get("d1")?.result?.files).toEqual(files);
  });

  it("reads a JSON string result", () => {
    const tests = workflowTests([testCall("d1", { result: JSON.stringify(passed) })], false);
    expect(tests.get("d1")?.result?.status).toBe("passed");
  });

  it("has no result when the output is not a test report", () => {
    const missingSteps = workflowTests([testCall("d1", { result: { status: "passed" } })], false);
    const missingStatus = workflowTests([testCall("d2", { result: { steps: [] } })], false);
    const error = workflowTests([testCall("d3", { result: "boom" })], false);
    expect(missingSteps.get("d1")).toEqual({ result: null, running: false });
    expect(missingStatus.get("d2")).toEqual({ result: null, running: false });
    expect(error.get("d3")).toEqual({ result: null, running: false });
  });

  it("keeps the latest call for a draft and tracks drafts separately", () => {
    const items = [
      user(),
      testCall("d1", { result: { ...passed, status: "failed" } }),
      testCall("d2", { result: passed }),
      testCall("d1", { result: passed }),
    ];
    const tests = workflowTests(items, false);
    expect([...tests.keys()].sort()).toEqual(["d1", "d2"]);
    expect(tests.get("d1")?.result?.status).toBe("passed");
  });
});

describe("draftsInTheWorks", () => {
  it("is the drafts made since the last message, while the reply runs", () => {
    const earlier = tool("DraftWorkflow", { result: draftResult() });
    const now = tool("ReviseWorkflow", { result: draftResult() });
    const items = [user(), earlier, agent(), user(), now, tool("Read")];
    expect([...draftsInTheWorks(items, true)]).toEqual([now.id]);
    expect(draftsInTheWorks(items, false).size).toBe(0);
  });
});

describe("currentWorkflowDrafts", () => {
  const names = (items: Parameters<typeof currentWorkflowDrafts>[0]) =>
    currentWorkflowDrafts(items).map((d) => d.name);

  it("is empty when there is no draft, and skips a call that did not produce one", () => {
    expect(currentWorkflowDrafts([user(), tool("Read"), agent()])).toEqual([]);
    const good = tool("DraftWorkflow", { result: draftResult({ name: "good" }) });
    const bad = tool("ReviseWorkflow", { result: { status: "invalid" } });
    expect(names([good, bad])).toEqual(["good"]);
  });

  it("keeps the newest draft of each workflow", () => {
    const report = tool("DraftWorkflow", { result: draftResult({ name: "Report", draft_id: "d1" }) });
    const mail = tool("DraftWorkflow", { result: draftResult({ name: "Mail", draft_id: "d2" }) });
    const renamed = tool("ReviseWorkflow", {
      arguments: { draft_id: "d1" },
      result: draftResult({ name: "Weekly report", draft_id: "d3" }),
    });
    const current = currentWorkflowDrafts([report, agent(), mail, agent(), renamed]);
    expect(current.map((d) => d.draftId)).toEqual(["d2", "d3"]);
  });

  it("groups changes to a saved task, and redrafts of the same name", () => {
    const a = tool("ReviseWorkflow", { result: draftResult({ name: "A", trigger_id: "t1" }) });
    const b = tool("ReviseWorkflow", { result: draftResult({ name: "A2", trigger_id: "t1" }) });
    const c = tool("DraftWorkflow", { result: draftResult({ name: "C" }) });
    const c2 = tool("DraftWorkflow", { result: draftResult({ name: "C" }) });
    expect(names([a, c, b, c2])).toEqual(["A2", "C"]);
  });
});

function completed(name: string, args: Record<string, unknown> = {}) {
  return tool(name, { arguments: args, result: "ok", isError: false });
}

describe("summarizeItem for the file tools", () => {
  it("reports the outcome of a write in both approval and tool rows", () => {
    const file = { arguments: { path: "out/report.docx" } };
    expect(summarizeItem(approval("Write", "denied", file))).toBe("Not allowed to write report.docx");
    expect(summarizeItem(approval("Write", "pending", file))).toBe("Write report.docx");
    const failure = { ...file, isError: true, result: "Access refused" };
    expect(summarizeItem(tool("Write", failure))).toBe("Failed to write report.docx");
    expect(summarizeItem(approval("WriteDocument", "approved", failure))).toBe("Failed to write report.docx");
    expect(summarizeItem(tool("Write", { ...file, isError: false }))).toBe("Wrote report.docx");
  });

  it("does not count refused writes as files written in a collapsed group", () => {
    const refused = approval("Write", "denied", { arguments: { path: "a.txt" } });
    const other = tool("Write", { arguments: { path: "b.txt" }, isError: false });
    expect(summarizeGroupParts([refused, other]).shown).toMatchObject([
      { verb: "Not allowed to write", object: "a.txt" }, { verb: "Wrote", object: "b.txt" },
    ]);
    const edit = approval("EditSlideText", "denied", { arguments: { path: "a.pptx" }, result: "Not run", isError: true });
    expect(summarizeGroupParts([edit]).shown).toEqual([{ verb: "Not allowed to change text in", object: "a.pptx" }]);
    expect(summarizeGroupParts([edit, { ...edit, id: "e2" }]).shown).toEqual([{ verb: "Not allowed: 2 actions", object: null }]);
    expect(summarizeGroupParts([{ ...other, isError: true }, other]).shown[0]).toMatchObject({
      verb: "Tried to write", object: "b.txt", failedCount: 1,
    });
  });

  it("reads as one human line", () => {
    expect(summarizeItem(completed("Read", { path: "notes/plan.md" }))).toBe("Read plan.md");
    expect(summarizeItem(completed("WriteDocument", { path: "out/report.docx" }))).toBe("Wrote report.docx");
    expect(summarizeItem(completed("Glob", { path: "docs/notes" }))).toBe("Listed notes");
  });

  it("quotes a desktop notification's message", () => {
    expect(summarizeItem(completed("PushNotification", { message: "The deck is ready." }))).toBe("Sent a notification: The deck is ready.");
    expect(summarizeItem(completed("CheckAgent"))).toBe("Checked on a sub-agent");
    expect(summarizeItem(completed("Monitor", { task_id: "ab12" }))).toBe("Watched the output of a background task");
  });

  it("keeps the PowerPoint tools' own wording under their new ids", () => {
    const deck = { path: "deck.pptx" };
    expect(summarizeItem(completed("SetSlideBackground", deck))).toBe("Set a slide background in deck.pptx");
    expect(summarizeItem(completed("AddTextBackdrop", deck))).toBe("Added a text backdrop to deck.pptx");
    expect(summarizeItem(completed("AddSlideChart", deck))).toBe("Added a chart to deck.pptx");
    expect(summarizeItem(completed("AddSlideImage", deck))).toBe("Added an image to deck.pptx");
  });

  it("says the model turned plan mode on", () => {
    expect(summarizeItem(completed("EnterPlanMode"))).toBe("Turned plan mode on");
  });

  it("distinguishes finding names from searching text, documents and the web", () => {
    const arguments_ = { query: "renewal" };
    expect(summarizeItem(completed("Glob", { pattern: "*.docx" }))).toBe("Found files matching *.docx");
    expect(summarizeItem(completed("Grep", arguments_))).toBe("Searched files: renewal");
    expect(summarizeItem(completed("WebSearch", arguments_))).toBe("Searched the web: renewal");
    expect(activityOf(tool("Grep", { arguments: arguments_ }))).toBe("Searching");
    expect(activityOf(tool("Glob"))).toBe("Reading");
    expect(activityOf(tool("Read"))).toBe("Reading");
    expect(activityOf(tool("Write"))).toBe("Writing");
    expect(activityOf(tool("MultiEdit"))).toBe("Editing");
    expect(summarizeItem(completed("DeleteFile", { path: "old.txt" }))).toBe("Deleted old.txt");
  });

  it("reads a Word tool's kind from its PascalCase id", () => {
    expect(activityOf(tool("WriteDocument"))).toBe("Writing");
    expect(activityOf(tool("ReadDocument"))).toBe("Reading");
    expect(activityOf(tool("ReadDocumentReview"))).toBe("Reading");
    expect(activityOf(tool("ReplaceDocumentText"))).toBe("Editing");
    expect(activityOf(tool("AcceptTrackedChanges"))).toBe("Editing");
    expect(activityOf(tool("DeleteFile"))).toBe("Working");
  });

  it("lists the workspace itself without a name", () => {
    expect(summarizeItem(completed("Glob", { path: "." }))).toBe("Listed files");
    expect(summarizeItem(completed("Glob"))).toBe("Listed files");
  });
});

describe("looking at pictures", () => {
  const view = (path: string) => tool("ViewImage", { arguments: { path }, result: { path } });

  it("names the picture or page one call showed", () => {
    expect(summarizeItem(view("scans/page1.png"))).toBe("Viewed page1.png");
    expect(summarizeItem(completed("ViewPage", { path: "site/index.html" }))).toBe("Viewed index.html");
    expect(summarizeItem(completed("ViewImage"))).toBe("Viewed an image");
  });

  it("counts successful images separately from failed attempts and an active retry", () => {
    const failed = { ...view("draft/proof.png"), isError: true, result: "Permission denied" };
    const retry = tool("ViewImage", { arguments: failed.arguments });
    const group = summarizeGroupParts([view("sent/proof.png"), failed, view("other.png"), retry], true);
    expect(group.shown).toEqual([
      { verb: "Viewed 2 images", object: "proof.png, other.png", glue: ": " },
      { verb: "Couldn’t view", object: "proof.png", failed: true },
    ]);
    expect(group.active).toMatchObject({ verb: "Viewing", object: "proof.png" });
  });

  it("never counts an all-failed group as viewed", () => {
    const failures = ["a.png", "b.png"].map(path => ({ ...view(path), isError: true }));
    expect(summarizeGroupParts(failures).shown).toEqual([
      { verb: "Couldn’t view 2 images", object: "a.png, b.png", glue: ": ", failed: true },
    ]);
  });

  it("folds a run of views into one line that still names the pictures", () => {
    const run = ["a.png", "b.png", "c.png", "d.png", "e.png"].map(view);
    expect(summarizeGroupParts(run.slice(0, 2)).shown).toEqual([{ verb: "Viewed 2 images", object: "a.png, b.png", glue: ": " }]);
    expect(summarizeGroupParts(run)).toEqual({
      shown: [{ verb: "Viewed 5 images", object: "a.png, b.png, c.png, +2 more", glue: ": " }],
      more: 0,
      active: null,
    });
  });

  it("counts opaque preview-like images without listing their names in a grouped headline", () => {
    const paths = Array.from({ length: 5 }, (_, i) => `preview/bf38e1c93a554e28aa8b1fd779c9231${i}.png`);
    const previews = paths.map(view);
    expect(summarizeGroupParts(previews).shown).toEqual([{ verb: "Viewed 5 images", object: null }]);
    expect(summarizeGroupParts([view("reference.png"), ...previews]).shown).toEqual([
      { verb: "Viewed 6 images", object: "reference.png", glue: ": " },
    ]);
    const failed = previews.slice(0, 2).map(item => ({ ...item, isError: true }));
    expect(summarizeGroupParts([...previews.slice(2), ...failed]).shown).toEqual([
      { verb: "Viewed 3 images", object: null },
      { verb: "Couldn’t view 2 images", object: null, failed: true },
    ]);
    expect(summarizeItem(previews[0])).toBe(`Viewed ${paths[0].split("/").at(-1)}`);
  });

  it("counts one picture viewed twice once, and pages apart from images", () => {
    expect(summarizeGroupParts([view("a.png"), view("shots/a.png")]).shown[0].verb).toBe("Viewed 2 images");
    expect(summarizeGroupParts([view("a.png"), view("a.png")]).shown).toEqual([{ verb: "Viewed", object: "a.png" }]);
    const pages = ["one.html", "two.html"].map((path) => tool("ViewPage", { arguments: { path }, result: {} }));
    expect(summarizeGroupParts(pages).shown[0].verb).toBe("Viewed 2 pages");
    expect(summarizeGroupParts([view("a.png"), pages[0]]).shown[0].verb).toBe("Viewed 2 files");
  });

  it("shows the views beside the other work of the same run", () => {
    const run = [tool("Read", { arguments: { path: "notes.md" }, result: "x" }), view("a.png"), view("b.png")];
    expect(summarizeGroupParts(run).shown.map((p) => p.verb)).toEqual(["Read", "Viewed 2 images"]);
  });
});

describe("an approval's summary", () => {
  const script = { script: "print(1)", description: "Print one" };
  it("names the action to come while it waits, and what was done once decided", () => {
    const waiting: LogItem = { id: "p", kind: "approval", toolName: "RunPython", arguments: script, status: "pending" };
    const approved: LogItem = { ...waiting, status: "approved", result: "1" };
    expect(summarizeItem(waiting as Extract<LogItem, { kind: "approval" }>)).toBe("Run a command: Print one");
    expect(summarizeItem(approved as Extract<LogItem, { kind: "approval" }>)).toBe("Ran a command: Print one");
  });
});

it("distinguishes pending, denied, failed and completed writes without translating file names", () => {
  const file = { arguments: { path: "out/report.docx" } };
  try {
    setLocale("zh-CN");
    expect(summarizeItem(approval("Write", "pending", file))).toBe("写入 report.docx");
    expect(summarizeItem(approval("Write", "denied", file))).toBe("未允许写入 report.docx");
    expect(summarizeItem(tool("Write", { ...file, isError: true }))).toBe("写入失败 report.docx");
    expect(summarizeItem(completed("Write", file.arguments))).toBe("已写入 report.docx");
  } finally {
    setLocale("en");
  }
});
