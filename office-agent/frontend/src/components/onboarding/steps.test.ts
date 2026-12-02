import { describe, expect, it } from "vitest";
import { doneFrom } from "./steps";
import { SCHEDULED_THREAD_PREFIX } from "../../lib/nav";

const ok = <T,>(value: T) => ({ status: "fulfilled" as const, value });
const none = { providers: undefined, folder: undefined, threads: undefined, servers: undefined };

describe("doneFrom", () => {
  it("ticks Add a model when the conversation has a model but no provider is listed", () => {
    // A key from the process environment: /api/providers is empty, the conversation still answers.
    expect(doneFrom({ ...none, providers: ok({}) }, true).model).toBe(true);
  });

  it("leaves Add a model open with no provider and no model", () => {
    expect(doneFrom({ ...none, providers: ok({}) }, false).model).toBe(false);
  });

  it("ticks Add a model once a provider is listed", () => {
    expect(doneFrom({ ...none, providers: ok({ deepseek: {} }) }, false).model).toBe(true);
  });

  it("leaves a step as it was when its answer failed or was not asked", () => {
    const failed = { status: "rejected" as const, reason: new Error("offline") };
    expect(doneFrom({ ...none, providers: failed, folder: failed }, false)).toEqual({});
  });

  it("counts a task only in a conversation that is not scheduled", () => {
    const threads = (id: string) => ok([{ thread_id: id, message_count: 2 }]);
    expect(doneFrom({ ...none, threads: threads("abc") }, false).task).toBe(true);
    expect(doneFrom({ ...none, threads: threads(`${SCHEDULED_THREAD_PREFIX}abc`) }, false).task).toBe(false);
  });
});
