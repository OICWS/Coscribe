// @vitest-environment jsdom
import { expect, it } from "vitest";
import type { SkillInfo } from "../../../types/plugins";
import { uploadCreationKey } from "./createdPlugins";

const skill: SkillInfo = {
  source_id: "user///weekly", source: "custom", origin: "local", name: "Weekly report",
  description: "", enabled: true, plugin: null, plugin_info: null, updated: "2026-12-29",
};

it("only offers marks for uploads and keys them by folder, independently of edits", () => {
  const uploaded = { ...skill, origin: "custom" } as const;
  const key = uploadCreationKey(uploaded);
  expect(key).not.toBeNull();
  expect(uploadCreationKey({ ...uploaded, updated: "2026-12-30" })).toBe(key);
  expect(uploadCreationKey({ ...uploaded, source_id: "user///copy" })).not.toBe(key);
  expect(uploadCreationKey(skill)).toBeNull();
  expect(uploadCreationKey({ ...uploaded, source: "github", source_repo: "team/weekly" })).toBeNull();
  expect(uploadCreationKey({ ...skill, source: "builtin", origin: "builtin" })).toBeNull();
});
