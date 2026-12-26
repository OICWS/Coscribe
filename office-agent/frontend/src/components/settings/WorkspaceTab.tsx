import { ws } from "../../lib/workspacesCopy";
import { t } from "../../lib/i18n";
import { useState } from "react";
import { folderName } from "../../lib/folderName";
import { AllowedFoldersDialog } from "./AllowedFoldersDialog";
import { EnvironmentsSection } from "./EnvironmentsSection";
import { SettingRow, SettingRows, secondaryButtonClass } from "./SettingRow";
import type { DirEntry } from "./fields";

interface WorkspaceTabProps {
  dirEntries: DirEntry[];
  onDirEntriesChange: (entries: DirEntry[]) => void;
}

const SHORT_ACCESS = { read: "read", "read-write": "readWrite", "read-write-delete": "all" } as const;

function allowedSummary(entries: DirEntry[]): string {
  if (entries.length === 0) return ws("none");
  const shown = entries.slice(0, 3).map((entry) => `${folderName(entry.path)} (${ws(SHORT_ACCESS[entry.permission])})`);
  const more = entries.length > 3 ? ws("more", { name: entries.length - 3 }) : "";
  return ws("summary", { name: shown.join(ws("separator")), detail: more });
}

export function WorkspaceTab({ dirEntries, onDirEntriesChange }: WorkspaceTabProps) {
  const [managing, setManaging] = useState(false);
  return (
    <div className="flex flex-col gap-8">
      <EnvironmentsSection active />
      <SettingRows>
        <SettingRow
          label={t("allowedFolders")}
          description={allowedSummary(dirEntries)}
          control={
            <button type="button" className={secondaryButtonClass} onClick={() => setManaging(true)}>
              {ws("manage")}
            </button>
          }
        />
      </SettingRows>
      {managing && <AllowedFoldersDialog entries={dirEntries} onChange={onDirEntriesChange} onClose={() => setManaging(false)} />}
    </div>
  );
}
