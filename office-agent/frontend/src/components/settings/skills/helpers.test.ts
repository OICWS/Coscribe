import { afterEach, describe, expect, it, vi } from "vitest";
import type { SkillInfo } from "../../../types/plugins";
import { buildFileTree, entryMatches, extension, listEntries, matches, PREVIEWABLE, shortDate, withoutFrontmatter } from "./helpers";

describe("extension", () => {
  it("returns the lower-cased extension of the last path segment", () => {
    expect(extension("scripts/Run.PY")).toBe("py");
    expect(extension("a.b/archive.tar.gz")).toBe("gz");
  });

  it("returns an empty string when the file name has no dot, even if a folder does", () => {
    expect(extension("README")).toBe("");
    expect(extension("my.dir/README")).toBe("");
    expect(extension("")).toBe("");
  });

  it("agrees with what the viewer can preview", () => {
    expect(PREVIEWABLE.has(extension("SKILL.md"))).toBe(true);
    expect(PREVIEWABLE.has(extension("logo.png"))).toBe(false);
  });
});

describe("shortDate", () => {
  afterEach(() => vi.useRealTimers());

  it("omits the year in the current year and shows it otherwise", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 5, 15));
    expect(shortDate(new Date(2026, 0, 5).toISOString())).not.toMatch(/2026/);
    expect(shortDate(new Date(2024, 0, 5).toISOString())).toMatch(/2024/);
  });
});

describe("matches", () => {
  it("is true for an empty or blank query", () => {
    expect(matches("", "anything")).toBe(true);
    expect(matches("   ", "anything")).toBe(true);
  });

  it("matches any text case-insensitively, after trimming the query", () => {
    expect(matches(" pdf ", "name", "Fills a PDF form")).toBe(true);
    expect(matches("zzz", "name", "description")).toBe(false);
  });
});

describe("buildFileTree", () => {
  it("nests folders and keeps files in order", () => {
    const tree = buildFileTree(["SKILL.md", "scripts/run.py", "scripts/lib/util.py", "scripts/b.sh"]);
    expect(tree.files).toEqual(["SKILL.md"]);
    const scripts = tree.dirs.get("scripts")!;
    expect(scripts.files).toEqual(["run.py", "b.sh"]);
    expect(scripts.dirs.get("lib")!.files).toEqual(["util.py"]);
  });

  it("is empty for no paths", () => {
    const tree = buildFileTree([]);
    expect(tree.files).toEqual([]);
    expect(tree.dirs.size).toBe(0);
  });
});

describe("withoutFrontmatter", () => {
  it("drops the leading YAML header", () => {
    expect(withoutFrontmatter("---\nname: x\ndescription: y\n---\n# Title\nbody")).toBe("# Title\nbody");
  });

  it("stops at the first closing line, keeping a later --- rule in the body", () => {
    expect(withoutFrontmatter("---\na: 1\n---\nbody\n---\nmore")).toBe("body\n---\nmore");
  });

  it("leaves text without a leading header, and a later --- rule, alone", () => {
    expect(withoutFrontmatter("# Title\n---\nbody\n---\n")).toBe("# Title\n---\nbody\n---\n");
  });
});

describe("listEntries", () => {
  const skill = (name: string, plugin: string | null, enabled = true, updated = "2026-11-01T00:00:00Z"): SkillInfo => ({
    name,
    description: `${name} skill`,
    source: "custom",
    enabled,
    updated,
    plugin,
    plugin_info: plugin ? { name: plugin, description: "", version: "", author: "", tools: [], unused: [] } : null,
  });

  it("folds a plugin's skills into one entry and keeps lone skills as they are", () => {
    const entries = listEntries([skill("a", null), skill("b", "kit", false), skill("c", "kit", true, "2026-11-05T00:00:00Z")]);
    expect(entries.map((e) => (e.kind === "skill" ? e.skill.name : e.info.name))).toEqual(["a", "kit"]);
    const kit = entries[1];
    expect(kit.kind === "plugin" && kit.skills.map((s) => s.name)).toEqual(["b", "c"]);
    expect(kit.kind === "plugin" && kit.enabled).toBe(true);
    expect(kit.kind === "plugin" && kit.updated).toBe("2026-11-05T00:00:00Z");
  });

  it("finds a plugin by the name of one of its skills", () => {
    const [kit] = listEntries([skill("brief", "marketing")]);
    expect(entryMatches("brie", kit)).toBe(true);
    expect(entryMatches("nothing", kit)).toBe(false);
  });
});

it("keeps same-name packages separate so users can select an individual source", () => {
  const skills = ["a", "b"].map((folder): SkillInfo => ({
    name: "summary", description: "Summarize", source: "custom", origin: "local",
    enabled: folder === "a", updated: "2026-12-01", source_id: folder + "/skills/summary",
    conflict: true, selected: folder === "a", plugin: "work",
    plugin_info: { source_id: folder, name: "work", description: "", version: "", author: "", tools: [], unused: [] },
  }));
  expect(listEntries(skills)).toHaveLength(2);
});
