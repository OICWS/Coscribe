import { expect, it } from "vitest";
import { setLocale } from "../../lib/i18n";
import { ws } from "../../lib/workspacesCopy";
import { CHECK_WORDS } from "./checkWords";
import { DIR_PERMISSION_OPTIONS } from "./fields";

it("switches folder labels, isolation details and workspace counts after startup", () => {
  expect(ws("sites", { count: 1 })).toBe("1 site allowed");
  expect(ws("sites", { count: 2 })).toBe("2 sites allowed");
  try {
    setLocale("zh-CN");
    expect(ws("sites", { count: 2 })).toBe("允许访问 2 个网站");
    expect(DIR_PERMISSION_OPTIONS.map((item) => item.label)).toEqual(["只读", "读写", "读写和删除"]);
    expect(CHECK_WORDS.network).toBe("禁止联网后仍能访问网络");
  } finally {
    setLocale("en");
  }
  expect(DIR_PERMISSION_OPTIONS[0].label).toBe("Read only");
});
