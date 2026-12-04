/**
 * The offer to save a login the person typed by hand in the Browser panel
 * (decision 0064). The page's content script reports a sign-in; this checks
 * it and hands it to the app window, which asks the person and saves it to
 * the keychain through the server. The password goes nowhere else: it is not
 * logged, kept or sent to the AI.
 */

export const LOGIN_OFFER_EVENT = "browser-panel:offer-login";
// preload/browserPanelContent.ts repeats this string: a sandboxed preload can't import it.
export const CONTENT_SIGNED_IN_CHANNEL = "browser-panel-content:signed-in";

export interface LoginOffer {
  threadId: string;
  host: string;
  username: string;
  password: string;
}

// The server's own limits (runtime/secret_store.py): shorter can't be blanked from replies.
const MIN_PASSWORD = 8;
const MAX_PASSWORD = 16384;
const MAX_USERNAME = 256;

/** The offer for a sign-in reported from `url`, or null. Not while the AI
 * drives the tab, since it signs in only with a login that is already saved.
 * The host is the tab's own address, never what the page says, and only
 * https, because only an https page is ever given a saved password. */
export function loginOffer(
  tab: { group: string; aiDriving: boolean },
  url: string,
  signIn: unknown,
): LoginOffer | null {
  if (tab.aiDriving || typeof signIn !== "object" || signIn === null) return null;
  let page: URL;
  try {
    page = new URL(url);
  } catch {
    return null;
  }
  if (page.protocol !== "https:" || !page.hostname.includes(".")) return null;
  const { username, password } = signIn as Record<string, unknown>;
  if (typeof username !== "string" || typeof password !== "string") return null;
  const user = username.trim();
  if (!user || user.length > MAX_USERNAME || [...user].some((c) => c.charCodeAt(0) < 32)) return null;
  if (password.length < MIN_PASSWORD || password.length > MAX_PASSWORD) return null;
  return { threadId: tab.group, host: page.hostname.toLowerCase(), username: user, password };
}
