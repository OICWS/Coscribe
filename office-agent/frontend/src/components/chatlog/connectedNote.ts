import { chat } from "../../lib/chatCopy";
// Mirrors conversation/connector_offer.py's connected_note and connector_wait.py's ready_note.
export const CONNECTED_NOTE_PREFIX = "[Connector connected]";

/** The connector, or connectors, a connected note names. */
export function connectedTitle(text: string): string {
  return /connected (.*?), which you offered|\] (.*?) finished connecting/.exec(text)?.slice(1).find(Boolean) ?? chat("plugin");
}
