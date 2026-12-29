// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import type { SkillInfo } from "../../../types/plugins";
import { localCreationKey, rememberSavedSkill } from "./createdPlugins";

const skill: SkillInfo = {
  source_id: "user///weekly", source: "custom", origin: "local", name: "Weekly report",
  description: "", enabled: true, plugin: null, plugin_info: null, updated: "2026-12-29",
};

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

it("only records a saved standalone skill in the matching folder and revision", async () => {
  const uploaded = { ...skill, origin: "custom" } as const;
  const copy = { ...skill, source_id: "user///copy" };
  vi.stubGlobal("fetch", vi.fn(async () => Response.json([copy, uploaded, skill])));
  await rememberSavedSkill(skill.name, "missing");
  await rememberSavedSkill("Other", "weekly");
  expect(localStorage.length).toBe(0);
  await rememberSavedSkill(skill.name, "weekly");
  const saved = JSON.parse(localStorage.getItem("coscribe.createdPlugins")!);
  expect(saved).toEqual([localCreationKey(skill)]);
  expect(saved).not.toContain(localCreationKey(uploaded));
  expect(saved).not.toContain(localCreationKey({ ...skill, updated: "2026-12-30" }));
  expect(localCreationKey({ ...skill, source_repo: "team/weekly" })).toBeNull();
  expect(localCreationKey({ ...skill, source: "builtin" })).toBeNull();
});
