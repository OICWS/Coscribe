import { useState } from "react";
import { t } from "../../../lib/i18n";
import { showScheduled, showSessions } from "../../../lib/nav";
import {
  clearPlace, formatBytes, openPlace,
  type ClearablePlace, type Cleared, type PlaceGroup, type PlaceId, type PlaceSize, type StoragePlace,
} from "../../../lib/storagePlaces";
import { refusal, st } from "../../../lib/storageCopy";
import { ConfirmDialog } from "../../ConfirmDialog";
import { FolderIcon, ReloadIcon } from "../../icons";
import { ListSkeleton } from "../../Skeleton";
import { SettingRow, SettingRows, SettingsSection, secondaryButtonClass } from "../SettingRow";
import type { SettingsCategory } from "../SettingsModal";
import { UploadsDialog } from "./UploadsDialog";
import { useStorage } from "./useStorage";

const GROUPS: PlaceGroup[] = ["clear", "yours", "reinstall", "elsewhere", "shown"];

export interface StorageTabProps {
  /** Another page of Settings, at the row with this name when one is given. */
  onOpenSetting: (category: SettingsCategory, label?: string) => void;
  /** Settings closes, and the page behind it shows. */
  onNavigate: () => void;
}

/** Where a place is managed, as what its Manage button does. */
function manager(id: PlaceId, { onOpenSetting, onNavigate }: StorageTabProps): (() => void) | null {
  switch (id) {
    case "python_packages":
    case "node_packages":
      return () => onOpenSetting("capabilities", t("packages"));
    case "libreoffice":
      return () => onOpenSetting("capabilities", t("libreOffice"));
    case "code":
      return () => onOpenSetting("capabilities", t("codex"));
    case "design_systems":
      return () => onOpenSetting("design-systems");
    case "skills":
      return () => onOpenSetting("skills");
    case "browser_data":
      return () => onOpenSetting("browser", t("browsing"));
    case "chats":
      return () => (onNavigate(), showSessions());
    case "scheduled":
      return () => (onNavigate(), showScheduled(null));
    default:
      return null;
  }
}

function sizeText(size: PlaceSize | "failed" | undefined): string {
  if (size === undefined) return "…";
  if (size === "failed") return st("sizeUnknown");
  return size.size === 0 && size.files === 0 ? st("empty") : formatBytes(size.size);
}

function outcome(done: Cleared): string {
  const freed = done.files > 0 ? st("freed", { size: formatBytes(done.freed) }) : done.left > 0 ? "" : st("nothingFreed");
  return [freed, done.left > 0 ? st("left", { count: done.left }) : ""].filter(Boolean).join(" ");
}

function ClearButton({ id, disabled, onDone }: { id: ClearablePlace; disabled: boolean; onDone: (note: string) => void }) {
  const [asking, setAsking] = useState(false);
  const [clearing, setClearing] = useState(false);
  const name = st(`name_${id}`);
  const clear = () => {
    setAsking(false);
    setClearing(true);
    onDone("");
    clearPlace(id)
      .then((done) => onDone(outcome(done)), (error: unknown) => onDone(refusal(error, st("clearFailed"))))
      .finally(() => setClearing(false));
  };
  return (
    <>
      <button type="button" className={secondaryButtonClass} disabled={disabled || clearing} aria-label={`${st("confirm")} · ${name}`} onClick={() => setAsking(true)}>
        {clearing ? st("clearing") : st("clear")}
      </button>
      {asking && (
        <ConfirmDialog
          title={st("confirmTitle", { name })} description={st(`clear_${id}`)}
          confirmLabel={st("confirm")} cancelLabel={st("cancel")} onCancel={() => setAsking(false)} onConfirm={clear}
        />
      )}
    </>
  );
}

function PlaceRow({ place, size, onMeasure, ...open }: { place: StoragePlace; size: PlaceSize | "failed" | undefined; onMeasure: (id: PlaceId) => Promise<void> } & StorageTabProps) {
  const { id, folder, group } = place;
  const [note, setNote] = useState("");
  const [choosing, setChoosing] = useState(false);
  const name = st(`name_${id}`);
  const manage = manager(id, open);
  const empty = typeof size === "object" && size.files === 0;
  const warning = typeof size === "object" && (size.linked ? st("linked") : size.unreadable ? st("partly") : "");
  return (
    <SettingRow
      label={name}
      description={
        <>
          {st(`about_${id}`)}
          {folder && <span className="mt-0.5 block truncate font-mono text-xs" title={folder}>{folder}</span>}
          {warning && <span className="mt-1 block">{warning}</span>}
          <span role="status" className={note ? "mt-1 block text-[var(--fg)]" : ""}>{note}</span>
        </>
      }
      control={
        <div className="flex items-center gap-3">
          <span data-testid={`size-${id}`} className="min-w-16 text-right text-sm tabular-nums">{sizeText(size)}</span>
          {folder && (
            <button
              type="button" aria-label={st("openFolder", { name })} title={st("openFolder", { name })}
              className="flex h-9 w-9 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
              onClick={() => void openPlace(id).catch(() => setNote(st("openFailed")))}
            >
              <FolderIcon className="h-4 w-4" />
            </button>
          )}
          {group === "clear" && (
            <ClearButton
              id={id as ClearablePlace} disabled={size === undefined || empty}
              onDone={(text) => {
                setNote(text);
                if (text) void onMeasure(id);
              }}
            />
          )}
          {manage && <button type="button" className={secondaryButtonClass} aria-label={`${st("manage")} · ${name}`} onClick={manage}>{st("manage")}</button>}
          {id === "uploads" && (
            <button type="button" className={secondaryButtonClass} disabled={size === undefined || empty} onClick={() => setChoosing(true)}>{st("choose")}</button>
          )}
          {/* An uploaded Doc takes its versions along, which are counted under Doc history. */}
          {choosing && <UploadsDialog onClose={() => setChoosing(false)} onMoved={() => void Promise.all([onMeasure(id), onMeasure("docs")])} />}
        </div>
      }
    />
  );
}

/** Settings › Storage: every place Coscribe writes, how large it is and what can be cleared. The
 * server has the list (web/storage.py). */
export function StorageTab(props: StorageTabProps) {
  const { places, failed, sizes, adding, refresh, measure } = useStorage();
  const total = Object.values(sizes).reduce((sum, size) => sum + (typeof size === "object" ? size.size : 0), 0);
  return (
    <div className="flex flex-col gap-8">
      <SettingsSection
        title={st("title")} description={st("about")}
        action={
          <button type="button" className={`${secondaryButtonClass} inline-flex items-center gap-2`} disabled={adding} onClick={refresh}>
            <ReloadIcon className="h-4 w-4" />{st("refresh")}
          </button>
        }
      >
        {places && (
          <div className="mt-4 flex items-baseline gap-3" aria-live="polite" aria-busy={adding}>
            <span className="text-sm text-[var(--muted)]">{st("total")}</span>
            <span data-testid="storage-total" className="text-2xl font-semibold tabular-nums">{formatBytes(total)}</span>
            {adding && <span className="text-sm text-[var(--muted)]">{st("adding")}</span>}
          </div>
        )}
        {failed && <p role="alert" className="mt-4 text-sm">{st("loadError")} <button type="button" className="underline" onClick={refresh}>{st("retry")}</button></p>}
        {!places && !failed && <ListSkeleton label={st("adding")} rows={6} className="mt-4" />}
      </SettingsSection>
      {places && GROUPS.map((group) => {
        // A download that isn't here takes no space; what can be cleared stays listed when empty.
        const shown = places.filter((place) => place.group === group && (place.exists || group === "clear"));
        return shown.length > 0 && (
          <SettingsSection key={group} title={st(`group_${group}`)} description={st(`groupAbout_${group}`)}>
            <SettingRows>
              {shown.map((place) => <PlaceRow key={place.id} place={place} size={sizes[place.id]} onMeasure={measure} {...props} />)}
            </SettingRows>
          </SettingsSection>
        );
      })}
    </div>
  );
}
