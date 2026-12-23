import { chat } from "./chatCopy";
import { goToThread, markPage } from "./nav";
import { forkThread } from "./rest";

/** /fork [name]: the copy opens as soon as it exists, unless the person has gone to another page
 * meanwhile; then it waits in the sidebar, where `onMade` lists it. The original stays as it was. */
export function forkAndOpen(
  threadId: string,
  title: string,
  name: string,
  onMade: () => void,
  onError: (message: string) => void,
): void {
  const stillHere = markPage();
  void forkThread(threadId, name.trim() || `${title} (fork)`).then((result) => {
    if ("error" in result) return onError(stillHere() ? result.error : chat("forkFailed", { name: title, reason: result.error }));
    if (stillHere()) goToThread(result.thread_id);
    onMade();
  });
}
