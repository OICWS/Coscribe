// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { DeckNotices, SlideSaveStatus } from "./SlideSaveStatus";
import { useSlideSaveNotice } from "./useSlideSaveNotice";

afterEach(() => {
  vi.unstubAllGlobals();
  setLocale("en");
});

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
  try {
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
    act(() => root.unmount());
  }
});

it("rewords a saved receipt when the app language changes, without losing an entry it does not know", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let status!: ReturnType<typeof useSlideSaveNotice>;
  function Panel() {
    status = useSlideSaveNotice("thread", "talk.pptx", "first");
    return <><SlideSaveStatus notice={status.notice} /><DeckNotices changed readOnly error={null} /></>;
  }
  const host = document.createElement("div");
  const root = createRoot(host);
  const draw = () => act(async () => root.render(<Panel />));
  try {
    await draw();
    act(() => status.show({ receipt: {
      requested: [
        "text slide 1 object obj-private", "insert slide 2 object obj-private", "delete slide 2 object obj-private",
        "edit slide 2 object obj-private", "color slide 3 icon icon-private", "text slide 1 shape 2", "move slide 1 to 4",
        "transition slide 5",
      ],
      allowed_consequences: [],
      collateral: [],
      unverified: ["Visual fidelity of slide 1 after SVG conversion", "Layout"],
    } }, "undo"));
    expect(host.querySelector("button")?.title).toBe("Save details");
    expect(status.notice?.summary).toBe("Undo saved · text on slide 1, inserted object on slide 2, deleted object on slide 2, "
      + "edited object on slide 2, edited icon on slide 3, text on slide 1, shape 2, move slide 1 to 4, transition slide 5");
    setLocale("zh-CN");
    await draw();
    expect(host.querySelector("[role=status]")?.getAttribute("aria-label")).toBe("幻灯片保存状态");
    expect(host.querySelector("button")?.title).toBe("保存详情");
    expect(host.querySelector("button")?.textContent).toBe("已保存");
    expect(host.querySelector("[role=region]")?.getAttribute("aria-label")).toBe("保存详情");
    expect(status.notice?.summary).toBe("已撤销并保存 · 第 1 张幻灯片的文字、在第 2 张幻灯片添加了对象、在第 2 张幻灯片删除了对象、"
      + "修改了第 2 张幻灯片的对象、修改了第 3 张幻灯片的图标、第 1 张幻灯片中形状 2 的文字、第 1 张幻灯片移到了第 4 张、transition slide 5");
    expect(status.notice?.warning).toBe("尚未核对 · 第 1 张幻灯片从 SVG 图片转换后，外观是否一致、Layout");
    expect(host.textContent).toContain("仅供查看");
    expect(host.textContent).not.toMatch(/Read-only|Review the changes|private/);
  } finally {
    act(() => root.unmount());
  }
});
