const assert = require("node:assert/strict");
const { mkdtempSync, rmSync, writeFileSync, readFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { UiPreferences } = require("../dist/main/uiPreferences.js");

const dir = mkdtempSync(join(tmpdir(), "coscribe-ui-preferences-"));
try {
  const path = join(dir, "ui-preferences.json");
  const store = new UiPreferences(path);
  assert.equal(store.read("coscribe.artifactsLayout"), null);
  const choices = {
    "coscribe.artifactsLayout": "list", "coscribe.toolbar.pinned": '["sidebar"]',
    "coscribe.panelLayout": "{}", "coscribe.collapsedGroups": '["group"]',
    "coscribe.taskPanel.collapsed": "one", "coscribe.taskDetailsOpen": "true",
    "coscribe.files.tree": "closed", "coscribe.files.wrap": "off",
    "coscribe.doc.look": "{}", "coscribe.scheduledSort": "name", "coscribe.taskView": "detailed",
    "coscribe.createdPlugins": JSON.stringify([JSON.stringify(["connector", "example"])]),
    "coscribe.recentModels": '["stub:model"]', "coscribe.deleteChatFiles": "1",
    "coscribe.closedDraftBars": '["draft"]', "coscribe-getting-started-hidden": "1",
    "coscribe-tour-done": "1"
  };
  for (const [key, value] of Object.entries(choices)) assert.equal(store.write(key, value), true);
  assert.equal(store.write("permission_mode", "never_ask"), false);
  assert.equal(store.read("permission_mode"), undefined);
  assert.equal(store.write("coscribe.artifactsLayout", "x".repeat(200000)), false);
  assert.equal(store.write("coscribe.artifactsLayout", {}), false);
  // Disjoint actions from two stale window snapshots never replace the whole list.
  assert.equal(store.setPin("a", true), '["a"]');
  assert.equal(store.setPin("b", true), '["a","b"]');
  assert.equal(store.setPin("a", false), '["b"]');
  const reopened = new UiPreferences(path);
  for (const [key, value] of Object.entries(choices)) assert.equal(reopened.read(key), value);
  assert.equal(reopened.read("coscribe.pinnedArtifacts"), '["b"]');
  writeFileSync(path, "{unreadable");
  const invalid = new UiPreferences(path);
  assert.equal(invalid.read("coscribe.artifactsLayout"), null);
  assert.equal(readFileSync(path, "utf8"), "{unreadable");
  assert.equal(invalid.write("coscribe.artifactsLayout", "list"), true);
  assert.equal(new UiPreferences(path).read("coscribe.artifactsLayout"), "list");
  console.log("UI preference persistence, disjoint pins, invalid data, allowlist: passed");
} finally {
  rmSync(dir, { recursive: true, force: true });
}
