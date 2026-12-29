// The names a start-up report may repeat from the server's log: the modules Coscribe ships and the
// classes they define. The app reads the list when the server, which could look them up, is not running.
const { mkdirSync, readFileSync, readdirSync, writeFileSync } = require("node:fs");
const { join } = require("node:path");

const root = join(__dirname, "..", "..", "office-agent", "src");
const modules = [];
const classes = [];
for (const entry of readdirSync(join(root, "coscribe"), { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !entry.name.endsWith(".py")) continue;
  const path = join(entry.parentPath, entry.name);
  const module = path.slice(root.length + 1, -3).replace(/[\\/]/g, ".");
  const imported = module.replace(/\.__init__$/, "");
  modules.push(module);
  if (imported !== module) modules.push(imported);
  for (const [, name] of readFileSync(path, "utf8").matchAll(/^class (\w+)\(/gm)) classes.push(`${imported}.${name}`);
}
if (!modules.includes("coscribe.web.app")) throw new Error(`the server's modules are not in ${root}`);
const out = join(__dirname, "..", "dist", "main");
mkdirSync(out, { recursive: true });
writeFileSync(join(out, "server-names.json"), JSON.stringify({ modules: modules.sort(), classes: classes.sort() }));
