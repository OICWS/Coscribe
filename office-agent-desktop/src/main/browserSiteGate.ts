/**
 * Keeps a step of the AI's on the sites its conversation may use in the browser (decision 0104):
 * the site it starts on, and every site a redirect, a link, a script or a new tab takes the page
 * to while the step runs. An address is decided before its request is sent. What a site's level
 * says is in browserPermissions.ts.
 */

import type { BrowserWindow, Session, WebContents } from "electron";
import { type Step, runningSteps, stepContext } from "./browserAgentSteps";
import { type Tab, allTabs, tabFor } from "./browserPanel";
import { checkSite, inSites, isAllowed, normalizeSite, requestPermission } from "./browserPermissions";

/** Marks a site a saved workflow needs the person's yes for, before its step runs again. The
 * server reads both marks. */
const NEEDS_SITE = "NEEDS_SITE_PERMISSION:";
/** Marks a workflow step kept from a site after it had done something, so that it isn't run again
 * and doesn't do that twice: the site, then the reason when it isn't only that no step names it. */
const STOPPED_AT_SITE = "STOPPED_AT_SITE:";

/** What the server sends with each step about the sites it may use. */
export interface SiteRules {
  network_sites?: unknown;
  browser_sites?: unknown;
  /** The sites a saved workflow's steps name or were allowed. */
  allowed_sites?: unknown;
  saved_workflow?: unknown;
}

/** The window whose Browser panel asks the person. */
let askIn: () => BrowserWindow | undefined = () => undefined;

/** The site of a web page's address; null for a blank or a local page. */
export function siteOf(url: string): string | null {
  try {
    const { protocol, hostname } = new URL(url);
    return protocol === "http:" || protocol === "https:" ? hostname : null;
  } catch {
    return null;
  }
}

/** Whether the AI may use `site` in this conversation now; throws when it may not at all. "ask"
 * is for the person at the panel, so a saved workflow never gets it: its steps were reviewed and
 * saved, which is consent to the sites they name, and a prompt would stall a run no one is
 * watching. It stops at any other site to ask the person instead. */
function siteRuling(site: string, threadId: string, rules: SiteRules): "allow" | "ask" {
  checkSite(site, rules.network_sites, rules.browser_sites);
  const named = rules.saved_workflow === true && (!Array.isArray(rules.allowed_sites) || inSites(site, rules.allowed_sites.map(String)));
  if (named || isAllowed(site, threadId, rules.browser_sites, rules.network_sites)) return "allow";
  if (rules.saved_workflow === true) throw new Error(`${NEEDS_SITE}${normalizeSite(site) ?? site}`);
  return "ask";
}

/** Goes on when the AI may use `site`, asking the person where the conversation asks. */
export async function useSite(site: string, threadId: string, rules: SiteRules, onAsk?: () => void): Promise<void> {
  if (siteRuling(site, threadId, rules) === "allow") return;
  onAsk?.();
  await requestPermission(site, threadId, askIn(), rules.browser_sites, rules.network_sites);
  // The person allowed it for the workspace, whose levels this step got before that.
  if (!isAllowed(site, threadId, rules.browser_sites, rules.network_sites)) {
    rules.browser_sites = { ...(rules.browser_sites as object | undefined), [normalizeSite(site) ?? site]: "allow" };
  }
}

function refuse(step: Step, site: string, error: unknown): Error {
  if (step.blocked) return step.blocked;
  let reason = error instanceof Error ? error.message : String(error);
  if (step.sites?.saved_workflow === true && step.acted && step.action !== "navigate") {
    reason = `${STOPPED_AT_SITE}${normalizeSite(site) ?? site} ${reason.startsWith(NEEDS_SITE) ? "" : reason}`.trimEnd();
  }
  return (step.blocked = new Error(reason));
}

/** The step whose page this is: the tab it works in, or one opened from there. */
function stepMoving(wc: WebContents | undefined): Step | undefined {
  const moving = wc && tabFor(wc);
  // The person's own move: they have taken the page over.
  if (!moving || moving.userControlled) return undefined;
  const steps = [...runningSteps.values()].filter((step) => step.threadId === moving.group && step.sites);
  // One the person used is theirs, unless the step works in it.
  if (moving.userTouched) return steps.find((step) => step.tabId === moving.id);
  let tab: Tab | undefined = moving;
  for (const seen = new Set<number>(); tab && !seen.has(tab.id); ) {
    seen.add(tab.id);
    const here: Tab = tab;
    const step = steps.find((s) => s.tabId === here.id);
    if (step) return step;
    tab = allTabs(here.group).find((t) => t.id === here.openerId);
  }
  // A step that opens a tab has none of its own yet.
  return steps.find((step) => step.tabId === undefined);
}

/** Decides the page's next address, and holds its request while the person is asked. A refused
 * one leaves the page where it was and fails the step. */
async function decideMove(step: Step, wc: WebContents, site: string): Promise<boolean> {
  try {
    if (step.blocked) throw step.blocked;
    if (siteRuling(site, step.threadId, step.sites!) === "ask") {
      const answer = useSite(site, step.threadId, step.sites!, step.onAsk);
      // A new tab can ask while the page it came from does.
      const asking = Promise.allSettled([step.asking, answer]).then(() => {
        if (step.asking === asking) step.asking = undefined;
      });
      step.asking = asking;
      await answer;
      if (step.stop) throw new Error("Stopped by the user.");
    }
    return true;
  } catch (error) {
    refuse(step, site, error);
    // Stopped first, so that the page stays instead of giving way to Chromium's error page.
    if (!wc.isDestroyed()) wc.stop();
    return false;
  }
}

/** Every address a tab's page itself goes to, redirects included, before it is asked for. */
export function guardSites(session: Session, getWindow: () => BrowserWindow | undefined): void {
  askIn = getWindow;
  session.webRequest.onBeforeRequest({ urls: ["http://*/*", "https://*/*"], types: ["mainFrame"] }, (details, callback) => {
    const wc = details.webContents;
    const step = stepMoving(wc);
    const site = siteOf(details.url);
    if (!step || !wc || !site) return callback({});
    void decideMove(step, wc, site).then((go) => callback({ cancel: !go }));
  });
  // Only told, so nothing waits on it: what the page or a frame in it has sent can't be taken back.
  session.webRequest.onSendHeaders({ urls: ["http://*/*", "https://*/*"], types: ["mainFrame", "subFrame", "xhr"] }, (details) => {
    if (details.method === "GET" || details.method === "HEAD") return;
    const step = stepMoving(details.webContents);
    if (step) step.acted = true;
  });
}

/** Where a page is once the step has done something there. One brought back from memory sends no
 * request, so it is checked here; a page the AI may not use is left for a blank one, unless the
 * person has taken it over, and the step fails. */
export async function checkLanding(page: WebContents | undefined): Promise<void> {
  const step = stepContext.getStore();
  if (!step?.sites) return;
  step.acted = true;
  while (step.asking && !step.stop) await new Promise((resolve) => setTimeout(resolve, 50));
  if (step.blocked) throw step.blocked;
  if (!page || page.isDestroyed()) return;
  const site = siteOf(page.getURL());
  if (!site) return;
  try {
    await useSite(site, step.threadId, step.sites, step.onAsk);
  } catch (error) {
    if (!tabFor(page)?.userControlled) void page.loadURL("about:blank").catch(() => undefined);
    throw refuse(step, site, error);
  }
}

/** The step's failure as the server gets it: why its page was stopped, when it was. */
export function stepError(step: Step, error: unknown): string {
  const said = error instanceof Error ? error.message : String(error);
  const blocked = step.blocked?.message;
  if (!blocked) return said;
  const marked = blocked.startsWith(NEEDS_SITE) || blocked.startsWith(STOPPED_AT_SITE);
  return marked || !said.includes(blocked) ? blocked : said;
}
