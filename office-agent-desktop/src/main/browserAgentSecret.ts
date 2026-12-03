/**
 * Typing a saved login's password (decision 0064). The value arrives from
 * the server with the login's hosts and goes into the page only as typed
 * input, only into an input of a frame that is https on one of those hosts.
 * Nothing here reads the field's value back or puts the value in an error:
 * a result or error reaches the model.
 */

import type { WebContents } from "electron";
import { locate } from "./browserAgentLocate";
import type { AgentFrame, TabCdp } from "./browserCdp";

/** The single actions, from browserAgent.ts (its `pageActions`), so this file adds no import cycle. */
export interface SecretInput {
  click(wc: WebContents, cdp: TabCdp, point: { x: number; y: number }, clickCount: number): Promise<void>;
  pressKey(cdp: TabCdp, combo: string): Promise<void>;
  settle(wc: WebContents): Promise<void>;
}

export interface TypedSecret { name: string; value: string; hosts: string[] }

// Types a password manager fills; a textarea or a search box is never a password's place.
const SECRET_INPUT_TYPES = new Set(["password", "text", "email", "tel", ""]);

/** Run in the page like pageAgent (browserAgentPage.ts), so self-contained:
 * where the field's frame is, what kind of field it is, whether it has focus,
 * and whether it holds anything -- never what. */
export function pageSecretField(_action: string, args: Record<string, unknown>): unknown {
  const w = window as unknown as { __coscribeAgent?: { refs: Map<string, WeakRef<Element>> } };
  const el = w.__coscribeAgent?.refs.get(String(args.ref))?.deref();
  if (!el?.isConnected) throw new Error(`No element with ref ${args.ref} on this page any more -- take a new browser_snapshot.`);
  let active: Element | null = document.activeElement;
  while (active?.shadowRoot?.activeElement) active = active.shadowRoot.activeElement;
  return {
    href: location.href,
    type: el instanceof HTMLInputElement ? el.type.toLowerCase() : null,
    focused: active === el,
    filled: el instanceof HTMLInputElement && el.value.length > 0,
  };
}

interface FieldState { href: string; type: string | null; focused: boolean; filled: boolean }

/** As the server's `host_allowed`: "a.b.com", or "*.b.com" for its subdomains but not b.com. */
export function hostAllowed(pattern: string, host: string): boolean {
  const h = host.toLowerCase();
  const p = pattern.toLowerCase();
  return p.startsWith("*.") ? h.endsWith(p.slice(1)) && h !== p.slice(2) : h === p;
}

export function checkSecret(raw: unknown): TypedSecret {
  const secret = raw as Partial<TypedSecret> | null;
  if (!secret || typeof secret.name !== "string" || typeof secret.value !== "string" || !secret.value ||
      !Array.isArray(secret.hosts) || !secret.hosts.length || !secret.hosts.every((h) => typeof h === "string")) {
    throw new Error("The secret to type didn't come with its value and hosts.");
  }
  return secret as TypedSecret;
}

/** The field's state, after checking it may take `secret`: an error names the secret, never the value. */
export async function secretField(cdp: TabCdp, frame: AgentFrame, ref: string, secret: TypedSecret, element: string): Promise<FieldState> {
  const state = await cdp.agent<FieldState>(frame, "check", { ref }, pageSecretField);
  let url: URL;
  try {
    url = new URL(state.href);
  } catch {
    throw new Error(`${element} is in a frame with no web address, so ${secret.name} isn't typed there.`);
  }
  if (url.protocol !== "https:") throw new Error(`${secret.name} is typed only over https, and ${element} is on ${url.protocol}//${url.host}.`);
  if (!secret.hosts.some((pattern) => hostAllowed(pattern, url.hostname))) {
    throw new Error(`${secret.name} may only be typed on ${secret.hosts.join(", ")}, and ${element} is on ${url.hostname}.`);
  }
  if (state.type === null || !SECRET_INPUT_TYPES.has(state.type)) {
    throw new Error(`${element} isn't a one-line text or password field, so ${secret.name} isn't typed there.`);
  }
  return state;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** browser_type with `{{secret:NAME}}`: the element it typed into, never what. */
export async function typeSecret(input: SecretInput, wc: WebContents, cdp: TabCdp, args: Record<string, unknown>): Promise<{ element: string }> {
  const secret = checkSecret(args.secret);
  const point = await locate(cdp, args.ref);
  await secretField(cdp, point.frame, point.inner, secret, point.element);
  await input.click(wc, cdp, point, 1);
  await sleep(100);
  await cdp.agent(point.frame, "select_all_in_focus");
  // Checked again just before the input: the click may have moved focus or
  // the frame navigated, and typed text goes to whatever has focus.
  const field = await secretField(cdp, point.frame, point.inner, secret, point.element);
  if (!field.focused) throw new Error(`${point.element} didn't take focus, so ${secret.name} wasn't typed; take a browser_snapshot.`);
  await cdp.input("Input.insertText", { text: secret.value });
  await sleep(150);
  if (!(await secretField(cdp, point.frame, point.inner, secret, point.element)).filled) {
    throw new Error(`${point.element} is still empty after typing ${secret.name}; the page may have redrawn -- take a browser_snapshot.`);
  }
  if (args.submit) {
    await sleep(100);
    await input.pressKey(cdp, "Enter");
  }
  await input.settle(wc);
  return { element: point.element };
}
