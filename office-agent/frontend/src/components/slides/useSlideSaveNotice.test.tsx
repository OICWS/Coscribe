// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useSlideSaveNotice } from "./useSlideSaveNotice";

afterEach(() => vi.unstubAllGlobals());

it("keeps unchecked fields visible and never reuses a receipt after a refusal or outside edit", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let status!: ReturnType<typeof useSlideSaveNotice>;
  function Panel({ revision }: { revision: string }) {
    status = useSlideSaveNotice("thread", "talk.pptx", revision);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  const receipt = {
    requested: ["text slide 1 shape 2"],
    allowed_consequences: ["Modified date"],
    collateral: [],
    unverified: ["Visual fidelity", "Layout"],
  };
  const lang = document.documentElement.lang;
  try {
    document.documentElement.lang = "zh-CN";
    await act(async () => root.render(<Panel revision="first" />));
    act(() => status.show({ receipt }));
    expect(status.notice?.summary).toBe("Saved · text on slide 1, shape 2");
    expect(status.notice?.warning).toBe("Not verified · Visual fidelity, Layout");
    expect(status.notice?.detail).toContain("Modified date");
    act(() => status.show({ receipt: { ...receipt, requested: ["text slide 3 object obj-private"] } }));
    expect(status.notice?.summary).toBe("Saved · text on slide 3");
    expect(status.notice?.detail).not.toContain("obj-private");
    act(() => status.setProblem("Another slide changed"));
    expect(status.notice).toBeNull();
    act(() => status.setProblem(null));
    expect(status.notice).toBeNull();

    act(() => status.show({ receipt: { ...receipt, requested: [], allowed_consequences: [] } }));
    expect(status.notice?.summary).toContain("No changes reported");
    expect(status.notice?.warning).toContain("Visual fidelity");
    const old = status;
    act(() => old.setProblem("Previous failure"));
    await act(async () => root.render(<Panel revision="second" />));
    expect(status.problem).toBeNull();
    act(() => status.show({ receipt }));
    act(() => {
      old.show({ receipt: { ...receipt, requested: ["late"] } });
      old.setProblem("Late failure");
      old.clear();
    });
    expect(status.problem).toBeNull();
    expect(status.notice?.summary).toContain("shape 2");
    act(() => status.setProblem("Save refused"));
    act(() => status.setProblem(null));
    expect(status.notice).toBeNull();
    act(() => status.show({ receipt }));
    expect(status.notice?.label).toBe("Saved");
    await act(async () => root.render(<Panel revision="first" />));
    expect(status.notice).toBeNull();
  } finally {
    document.documentElement.lang = lang;
    act(() => root.unmount());
  }
});
