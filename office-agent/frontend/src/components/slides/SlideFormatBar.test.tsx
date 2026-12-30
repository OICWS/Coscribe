// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { SlideFormatBar } from "./SlideFormatBar";

afterEach(() => {
  setLocale("en");
  vi.unstubAllGlobals();
});

it("translates the open style menu without changing the preset sent to the editor", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const actions = { preset: vi.fn(), colour: vi.fn(), align: vi.fn(), toggle: vi.fn(), comment: vi.fn(), more: vi.fn() };
  const render = () => act(async () => root.render(
    <SlideFormatBar x={45} y={30} bottom={120} width={960} frame={null} zoom={1} colours={["#112233"]}
      text={{ preset: "Lead", size: 108, bold: false, italic: false, underline: false, colour: "#112233", align: "left", list: false }}
      actions={actions} />,
  ));
  const button = (label: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
  const choices = () => Array.from(document.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]'));
  try {
    setLocale("en");
    await render();
    expect(button("Text style").textContent).toContain("Lead");
    await act(async () => button("Text style").click());
    expect(choices().map((el) => el.textContent)).toEqual(["Title", "Heading", "Lead", "Body", "Caption"]);
    setLocale("zh-CN");
    await render();
    expect(choices().map((el) => el.textContent)).toEqual(["标题", "小标题", "导语", "正文", "说明文字"]);
    expect(button("文字样式").textContent).toContain("导语");
    await act(async () => choices()[3].click());
    expect(actions.preset).toHaveBeenCalledWith("Body");
    expect(button("加粗").title).toBe("加粗");
    await act(async () => button("加粗").click());
    expect(actions.toggle).toHaveBeenCalledWith("bold");
    await act(async () => button("文字颜色").click());
    const picker = host.querySelector('[role="dialog"]')!;
    expect(picker.textContent).toContain("主题");
    await act(async () => Array.from(picker.querySelectorAll("button")).find((el) => el.textContent === "自定义")!.click());
    expect(picker.querySelector('[aria-label="十六进制颜色"]')).toBeTruthy();
    expect(picker.textContent).toContain("应用");
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});
