import { afterEach, describe, expect, it, vi } from "vitest";
import { updateDesktopPin } from "./usePins";

afterEach(() => vi.unstubAllGlobals());

describe("unavailable pin storage", () => {
  it("falls back when the bridge fails", () => {
    vi.stubGlobal("window", {
      coscribeDesktop: { setUiArtifactPin: () => { throw new Error("storage blocked"); } },
    });
    expect(updateDesktopPin("a", true)).toBeUndefined();
  });
  it("returns the desktop pin update even when browser storage events cannot be sent", () => {
    vi.stubGlobal("window", {
      coscribeDesktop: { setUiArtifactPin: () => '["a"]' },
      get localStorage() { throw new Error("storage blocked"); },
    });
    expect(updateDesktopPin("a", true)).toBe('["a"]');
  });
});
