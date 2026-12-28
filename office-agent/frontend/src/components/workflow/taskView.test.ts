import { afterEach, describe, expect, it, vi } from "vitest";
import { loadTaskView, saveTaskView } from "./taskView";
import { readStored, writeStored } from "../../lib/storage";

function unavailable(): never { throw new Error("storage blocked"); }

afterEach(() => vi.unstubAllGlobals());

describe("unavailable UI preference storage", () => {
  it("keeps the caller's defaults when browser storage cannot be accessed", () => {
    vi.stubGlobal("window", { get localStorage() { return unavailable(); } });
    expect(readStored("coscribe.taskView")).toBeNull();
    expect(loadTaskView()).toBe("simple");
    expect(() => saveTaskView("detailed")).not.toThrow();
  });

  it("does not throw when the desktop bridge fails", () => {
    vi.stubGlobal("window", {
      coscribeDesktop: { readUiPreference: unavailable, writeUiPreference: unavailable },
    });
    expect(readStored("coscribe.taskView")).toBeNull();
    expect(loadTaskView()).toBe("simple");
    expect(() => writeStored("coscribe.taskView", "detailed")).not.toThrow();
  });

});
