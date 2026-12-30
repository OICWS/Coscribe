/** The forms of the verb an English title starts with. Titles are written in the past ("Wrote"), so
 * a running call needs the first form here ("Writing") and one that hasn't run the second
 * ("Write"). Any other word, Chinese ones included, stays as it is. */
const FORMS: Record<string, [present: string, base: string]> = {
  Wrote: ["Writing", "Write"], Read: ["Reading", "Read"], Edited: ["Editing", "Edit"],
  Changed: ["Changing", "Change"], Listed: ["Listing", "List"], Searched: ["Searching", "Search"],
  Found: ["Finding", "Find"], Viewed: ["Viewing", "View"], Checked: ["Checking", "Check"],
  Compared: ["Comparing", "Compare"], Reviewed: ["Reviewing", "Review"], Copied: ["Copying", "Copy"],
  Moved: ["Moving", "Move"], Deleted: ["Deleting", "Delete"], Duplicated: ["Duplicating", "Duplicate"],
  Converted: ["Converting", "Convert"], Downloaded: ["Downloading", "Download"],
  Uploaded: ["Uploading", "Upload"], Added: ["Adding", "Add"], Embedded: ["Embedding", "Embed"],
  Replaced: ["Replacing", "Replace"], Cropped: ["Cropping", "Crop"], Merged: ["Merging", "Merge"],
  Accepted: ["Accepting", "Accept"], Rejected: ["Rejecting", "Reject"], Built: ["Building", "Build"],
  Made: ["Making", "Make"], Previewed: ["Previewing", "Preview"], Charted: ["Charting", "Chart"],
  Recalculated: ["Recalculating", "Recalculate"], Measured: ["Measuring", "Measure"], Set: ["Setting", "Set"],
  Saved: ["Saving", "Save"], Filled: ["Filling", "Fill"], Opened: ["Opening", "Open"], Went: ["Going", "Go"],
  Took: ["Taking", "Take"], Pointed: ["Pointing", "Point"], Scrolled: ["Scrolling", "Scroll"],
  Waited: ["Waiting", "Wait"], Managed: ["Managing", "Manage"], Pasted: ["Pasting", "Paste"],
  Clicked: ["Clicking", "Click"], Typed: ["Typing", "Type"], Pressed: ["Pressing", "Press"],
  Chose: ["Choosing", "Choose"], Worked: ["Working", "Work"], Dragged: ["Dragging", "Drag"],
  Answered: ["Answering", "Answer"], Ran: ["Running", "Run"], Started: ["Starting", "Start"],
  Stopped: ["Stopping", "Stop"], Watched: ["Watching", "Watch"], Signaled: ["Signaling", "Signal"],
  Delegated: ["Delegating", "Delegate"], Asked: ["Asking", "Ask"], Sent: ["Sending", "Send"],
  Created: ["Creating", "Create"], Updated: ["Updating", "Update"], Proposed: ["Proposing", "Propose"],
  Drafted: ["Drafting", "Draft"], Revised: ["Revising", "Revise"], Tested: ["Testing", "Test"],
  Turned: ["Turning", "Turn"], Loaded: ["Loading", "Load"], Looked: ["Looking", "Look"],
  Suggested: ["Suggesting", "Suggest"], Paused: ["Pausing", "Pause"], Resumed: ["Resuming", "Resume"],
  Reacted: ["Reacting", "React"], Used: ["Using", "Use"],
};

function inForm(title: string, form: 0 | 1): string {
  return title.replace(/^\w+/, (verb) => (Object.hasOwn(FORMS, verb) ? FORMS[verb][form] : verb));
}

/** "Ran a command" -> "Running a command", while the call runs. */
export const presentTense = (title: string) => inForm(title, 0);

/** "Ran a command" -> "Run a command", while the call waits to be approved. */
export const baseForm = (title: string) => inForm(title, 1);

/** "Ran a command" -> "run a command", after "Failed to" or "Not allowed to". */
export function toInfinitive(title: string): string {
  const base = baseForm(title);
  return base.charAt(0).toLowerCase() + base.slice(1);
}
