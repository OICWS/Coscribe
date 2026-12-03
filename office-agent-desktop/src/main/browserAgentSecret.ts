/**
 * Typing a saved login's password (decision 0064). The value arrives from
 * the server with the login's hosts and goes only into an input of a frame
 * that is https on one of those hosts. The check and the write run in one
 * synchronous script in that frame, so nothing (a navigation, a focus change)
 * can come between them; the value is sent to the frame only after a check
 * without it passed. Nothing here reads the field's value back or puts the
 * value in an error: a result or error reaches the model.
 */

import type { WebContents } from "electron";
import { locate } from "./browserAgentLocate";
import type { TabCdp } from "./browserCdp";

/** The single actions, from browserAgent.ts (its `pageActions`), so this file adds no import cycle. */
export interface SecretInput {
  pressKey(cdp: TabCdp, combo: string): Promise<void>;
  settle(wc: WebContents): Promise<void>;
}

export interface TypedSecret { name: string; value: string; hosts: string[] }

type Refusal = { refused: "address" | "https" | "host" | "field"; where: string };

/** Run in the page like pageAgent (browserAgentPage.ts), so self-contained. "check" says
 * whether the field may take a login for `hosts`; "fill" checks the same and, in the same
 * task, writes `value` with the value setter frameworks watch. Neither returns the value. */
export function pageSecretField(action: string, args: Record<string, unknown>): unknown {
  const w = window as unknown as { __coscribeAgent?: { refs: Map<string, WeakRef<Element>> } };
  const el = w.__coscribeAgent?.refs.get(String(args.ref))?.deref();
  if (!el?.isConnected) throw new Error(`No element with ref ${args.ref} on this page any more -- take a new browser_snapshot.`);
  let url: URL;
  try {
    url = new URL(location.href);
  } catch {
    return { refused: "address", where: "" };
  }
  if (url.protocol !== "https:") return { refused: "https", where: `${url.protocol}//${url.host}` };
  const host = url.hostname.toLowerCase();
  const ok = (args.hosts as string[]).some((pattern) => {
    const p = pattern.toLowerCase();
    return p.startsWith("*.") ? host.endsWith(p.slice(1)) && host !== p.slice(2) : host === p;
  });
  if (!ok) return { refused: "host", where: host };
  // Types a password manager fills; a textarea or a search box is never a password's place.
  if (!(el instanceof HTMLInputElement) || !["password", "text", "email", "tel", ""].includes(el.type.toLowerCase())) {
    return { refused: "field", where: host };
  }
  if (action !== "fill") return {};
  el.focus();
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(el, String(args.value));
  el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText" }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return { filled: el.value.length > 0 };
}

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

/** The refusal as the model reads it: it names the secret, never the value. */
function refusal(secret: TypedSecret, element: string, state: Refusal): Error {
  if (state.refused === "address") return new Error(`${element} is in a frame with no web address, so ${secret.name} isn't typed there.`);
  if (state.refused === "https") return new Error(`${secret.name} is typed only over https, and ${element} is on ${state.where}.`);
  if (state.refused === "host") return new Error(`${secret.name} may only be typed on ${secret.hosts.join(", ")}, and ${element} is on ${state.where}.`);
  return new Error(`${element} isn't a one-line text or password field, so ${secret.name} isn't typed there.`);
}

/** browser_type with `{{secret:NAME}}`: the element it typed into, never what. */
export async function typeSecret(input: SecretInput, wc: WebContents, cdp: TabCdp, args: Record<string, unknown>): Promise<{ element: string }> {
  const secret = checkSecret(args.secret);
  const point = await locate(cdp, args.ref);
  const where = { ref: point.inner, hosts: secret.hosts };
  const checked = await cdp.agent<Refusal | { refused?: undefined }>(point.frame, "check", where, pageSecretField);
  if (checked.refused) throw refusal(secret, point.element, checked);
  const done = await cdp.agent<Refusal | { refused?: undefined; filled: boolean }>(point.frame, "fill", { ...where, value: secret.value }, pageSecretField);
  if (done.refused) throw refusal(secret, point.element, done);
  if (!done.filled) throw new Error(`${point.element} is still empty after typing ${secret.name}; the page may have redrawn -- take a browser_snapshot.`);
  if (args.submit) await input.pressKey(cdp, "Enter");
  await input.settle(wc);
  return { element: point.element };
}
