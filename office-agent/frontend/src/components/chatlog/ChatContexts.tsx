import { useMemo, useState, type ReactNode } from "react";
import { filesByName } from "../../lib/fileMentions";
import { type LogItem } from "../../state/reducer";
import { DraftCardsContext, type DraftCards } from "../workflow";
import { FolderActionsContext, type FolderActions } from "../folderActions";
import { questionCardStates } from "../../lib/questionCards";
import { ConnectorTools, FileCheckRevision, QuestionCardStates, ThreadFiles } from "./contexts";

/** What the transcript's parts read from their surroundings: the connectors' tools, the folder
 * actions, the draft cards' and question cards' state, and the files this conversation made (for chips in a reply). */
export function ChatContexts({
  connectorTools,
  folderActions,
  cards,
  items,
  olderItems,
  children,
}: {
  connectorTools: ReadonlySet<string>;
  folderActions: FolderActions | null;
  cards: DraftCards;
  items: LogItem[];
  olderItems: LogItem[];
  children: ReactNode;
}) {
  const { files: nextFiles, revision } = useMemo(() => {
    const calls = [...olderItems, ...items].filter((item) => item.kind === "tool" || item.kind === "approval");
    return { files: filesByName(calls), revision: calls.filter((call) => call.result !== undefined).length };
  }, [items, olderItems]);
  // A text delta replaces items. Keep the context stable unless a chip name or its target changes.
  const [files, setFiles] = useState(nextFiles);
  if (files.size !== nextFiles.size || [...nextFiles].some(([name, path]) => files.get(name) !== path)) {
    setFiles(nextFiles);
  }
  const questionCards = useMemo(() => questionCardStates([...olderItems, ...items]), [items, olderItems]);
  return (
    <ConnectorTools.Provider value={connectorTools}>
      <ThreadFiles.Provider value={files}>
        <FolderActionsContext.Provider value={folderActions}>
          <DraftCardsContext.Provider value={cards}>
            <FileCheckRevision.Provider value={revision}>
              <QuestionCardStates.Provider value={questionCards}>{children}</QuestionCardStates.Provider>
            </FileCheckRevision.Provider>
          </DraftCardsContext.Provider>
        </FolderActionsContext.Provider>
      </ThreadFiles.Provider>
    </ConnectorTools.Provider>
  );
}
