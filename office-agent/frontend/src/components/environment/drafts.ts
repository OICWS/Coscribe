import { msg } from "../../lib/workspaceCopy";
import { useEffect, useState } from "react";
import { getCapabilities, getScriptIsolation } from "../../lib/rest";
import type { BrowserLevel, Capabilities, NetworkAccess, ScriptIsolation } from "../../types/settings";

/** What this computer allows (Settings › Capabilities) and whether its isolation check passed:
 * an environment can only narrow these. */
export function useMachineLimits() {
  const [isolation, setIsolation] = useState<ScriptIsolation | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  useEffect(() => {
    let cancelled = false;
    getScriptIsolation()
      .then((result) => !cancelled && setIsolation(result))
      .catch(() => !cancelled && setIsolation({ state: "failed", failed: "start a script in isolation", detail: "" }));
    getCapabilities()
      .then((result) => !cancelled && setCapabilities(result))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  return { isolation, capabilities };
}

export type MachineLimits = ReturnType<typeof useMachineLimits>;

export type SitesMode = "none" | "listed" | "any";

/** How far the workspace's conversations may reach the internet. "Any site" is kept as limited to
 * every site unless scripts may go online too, which only full allows. */
export function useNetworkDraft(initial: NetworkAccess) {
  const everySite = initial.mode === "full" || initial.domains.includes("*");
  const [mode, setMode] = useState<SitesMode>(initial.mode === "none" ? "none" : everySite ? "any" : "listed");
  const [scriptsOnline, setScriptsOnline] = useState(initial.mode === "full");
  const levelled = Object.keys(initial.browser ?? {});
  // Kept while another mode is chosen, so switching back does not lose the list. With any site
  // the list holds only the sites given a browser level.
  const [sites, setSites] = useState([...new Set([...initial.domains.filter((domain) => domain !== "*"), ...levelled])]);
  const [levels, setLevels] = useState<Record<string, BrowserLevel>>(initial.browser ?? {});
  // An explicit Ask overrides a parent rule. A listed domain with no choice still inherits it.
  const browser = Object.fromEntries(sites.filter((site) => levels[site]).map((site) => [site, levels[site]]));
  const withLevels = (network: NetworkAccess): NetworkAccess => (Object.keys(browser).length > 0 ? { ...network, browser } : network);
  const current: NetworkAccess =
    mode === "none"
      ? { mode: "none", domains: [] }
      : mode === "listed"
        ? withLevels({ mode: "limited", domains: sites })
        : withLevels(scriptsOnline ? { mode: "full", domains: [] } : { mode: "limited", domains: ["*"] });
  const remove = (site: string) => setSites((list) => list.filter((s) => s !== site));
  const levelOf = (site: string): BrowserLevel => {
    for (let host = site; host.includes("."); host = host.slice(host.indexOf(".") + 1)) {
      if (browser[host]) return browser[host];
    }
    return "ask";
  };
  const setLevel = (site: string, level: BrowserLevel) => setLevels((all) => ({ ...all, [site]: level }));
  // A new site shown as Ask each time is saved as that. One a parent allows or keeps out follows it.
  const add = (site: string) => {
    setSites((list) => (list.includes(site) ? list : [...list, site]));
    if (!levels[site] && levelOf(site) === "ask") setLevel(site, "ask");
  };
  return { mode, setMode, scriptsOnline, setScriptsOnline, sites, add, remove, levelOf, setLevel, current };
}

export type NetworkDraft = ReturnType<typeof useNetworkDraft>;

export interface RunSwitches {
  scripts: boolean;
  commands: boolean;
  unisolated: boolean;
}

/** One line for the Scripts and commands row: what this environment's conversations may run. */
export function runSummary(run: RunSwitches, limits: MachineLimits): string {
  const scriptsOn = run.scripts && limits.capabilities?.scripts !== false;
  const commandsOn = run.commands && limits.capabilities?.commands === true;
  const failed = limits.isolation?.state === "failed";
  const scripts = !scriptsOn
    ? msg("off")
    : failed
      ? run.unisolated
        ? msg("unrestricted")
        : msg("failedCheck")
      : msg("scripts");
  return msg("summary", { scripts, commands: commandsOn ? msg("on") : msg("noCommands") });
}
