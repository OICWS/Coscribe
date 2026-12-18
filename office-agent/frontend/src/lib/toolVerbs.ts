/** The tense a tool row's verb takes: past once a call is done ("Wrote"), present while it runs
 * ("Writing"), and the base form while it waits for approval ("Write"). */

const PRESENT_TENSE: Record<string, string> = {
  Wrote: "Writing",
  Read: "Reading",
  Edited: "Editing",
  Listed: "Listing",
  Searched: "Searching",
  Downloaded: "Downloading",
  Added: "Adding",
  Updated: "Updating",
  Deleted: "Deleting",
  Removed: "Removing",
  Installed: "Installing",
  Uninstalled: "Uninstalling",
  Created: "Creating",
  Ran: "Running",
  Started: "Starting",
  Checked: "Checking",
  Killed: "Stopping",
  Formatted: "Formatting",
  Recalculated: "Recalculating",
  Saved: "Saving",
  Asked: "Asking",
  Delegated: "Delegating",
  Loaded: "Loading",
  Set: "Setting",
  Tested: "Testing",
  Opened: "Opening",
  Fetched: "Fetching",
  Drafted: "Drafting",
  Revised: "Revising",
  Proposed: "Proposing",
  Viewed: "Viewing",
};

/** "Wrote" -> "Writing"; a verb with no known present form stays as is. */
export function presentTense(verb: string): string {
  const space = verb.indexOf(" ");
  const first = space === -1 ? verb : verb.slice(0, space);
  const present = PRESENT_TENSE[first];
  return present ? present + verb.slice(first.length) : verb;
}

const BASE_FORM: Record<string, string> = {
  Wrote: "Write", Read: "Read", Edited: "Edit", Listed: "List", Searched: "Search", Downloaded: "Download",
  Added: "Add", Updated: "Update", Deleted: "Delete", Removed: "Remove", Installed: "Install",
  Uninstalled: "Uninstall", Created: "Create", Ran: "Run", Started: "Start", Checked: "Check", Killed: "Stop",
  Formatted: "Format", Recalculated: "Recalculate", Saved: "Save", Asked: "Ask", Delegated: "Delegate",
  Loaded: "Load", Set: "Set", Tested: "Test", Opened: "Open", Fetched: "Fetch", Drafted: "Draft",
  Revised: "Revise", Proposed: "Propose", Viewed: "View", Used: "Use", Handed: "Hand", Moved: "Move", Copied: "Copy",
  Renamed: "Rename", Sent: "Send", Applied: "Apply", Converted: "Convert", Replaced: "Replace",
};

/** "Ran a command" -> "Run a command", for a call still waiting to be approved; a verb with no
 * known base form stays as is. */
export function baseForm(verb: string): string {
  const space = verb.indexOf(" ");
  const first = space === -1 ? verb : verb.slice(0, space);
  const base = BASE_FORM[first];
  return base ? base + verb.slice(first.length) : verb;
}

/** A denied write never ran. Preserve any object included in a fallback verb. */
export function unsuccessfulWrite(verb: string, outcome: "denied" | "failed"): string {
  return verb.replace(/^Wrote\b/, outcome === "denied" ? "Write denied for" : "Failed to write");
}
