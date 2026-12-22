import { ws } from "../../lib/workspacesCopy";
import { t } from "../../lib/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { deleteEnvironment, getEnvironments } from "../../lib/rest";
import type { Environment } from "../../types/settings";
import { ConfirmDialog } from "../ConfirmDialog";
import { DEFAULT_ENVIRONMENT, EnvironmentDialog, whereItsConversationsGo } from "../EnvironmentDialog";
import { MoreIcon, PencilIcon, PlusIcon, TrashIcon } from "../icons";
import { itemClass, menuClass } from "../menuStyle";
import { SettingsSection, secondaryButtonClass } from "./SettingRow";
import { ListSkeleton } from "../Skeleton";

/** How far it reaches beyond its folders, in a line. */
function accessSummary(environment: Environment): string {
  const everySite = environment.network.mode === "full" || environment.network.domains.includes("*");
  const network = environment.network.mode === "none" ? ws("offline") : everySite ? ws("online") : ws("sites", { count: environment.network.domains.length });
  const extras = [environment.secrets.length > 0 && ws("secrets", { count: environment.secrets.length }), Object.keys(environment.variables).length > 0 && ws("variables")].filter(Boolean);
  return [network, ...extras].join(" · ");
}

function usedBy(environment: Environment): string {
  if (environment.id === DEFAULT_ENVIRONMENT) return ws("fallback");
  const parts = [environment.used_by > 0 && ws("chats", { count: environment.used_by }), environment.tasks > 0 && ws("tasks", { count: environment.tasks })].filter(Boolean);
  return parts.length > 0 ? parts.join(ws("separator")) : ws("unused");
}

const columns = "grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)_32px] gap-4";

function RowMenu({ environment, onEdit, onDelete }: { environment: Environment; onEdit: () => void; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => !ref.current?.contains(event.target as Node) && setOpen(false);
    window.addEventListener("mousedown", onPointer);
    return () => window.removeEventListener("mousedown", onPointer);
  }, [open]);
  const choose = (action: () => void) => () => {
    setOpen(false);
    action();
  };
  return (
    <div
      ref={ref}
      className="relative"
      onKeyDown={(event) => {
        // Taken here so Settings, which closes on Escape, stays open.
        if (open && event.key === "Escape") {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        aria-label={ws("menu", { name: environment.name })}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => setOpen(!open)}
      >
        <MoreIcon className="h-4 w-4 rotate-90" />
      </button>
      {open && (
        <div role="menu" aria-label={ws("menu", { name: environment.name })} className={`${menuClass} absolute right-0 top-full mt-1 w-40`}>
          <button type="button" role="menuitem" className={itemClass} onClick={choose(onEdit)}>
            <PencilIcon className="h-3.5 w-3.5" /> {ws("edit")}
          </button>
          {environment.id !== DEFAULT_ENVIRONMENT && (
            <button type="button" role="menuitem" className={`${itemClass} text-[var(--danger)]`} onClick={choose(onDelete)}>
              <TrashIcon className="h-3.5 w-3.5" /> {ws("delete")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** Every environment in a table, edited in the same dialog the message box's picker opens. */
export function EnvironmentsSection({ active }: { active: boolean }) {
  const [environments, setEnvironments] = useState<Environment[] | null>(null);
  const [editing, setEditing] = useState<string | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Environment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => {
    getEnvironments()
      .then((result) => setEnvironments(result.environments))
      .catch(() => setEnvironments([]));
  }, []);
  useEffect(() => {
    if (active) reload();
  }, [active, reload]);

  const remove = async (environment: Environment) => {
    setDeleting(null);
    const result = await deleteEnvironment(environment.id);
    setError("error" in result ? result.error : null);
    reload();
  };

  return (
    <SettingsSection
      title={environments ? t("workspaceCount", { count: environments.length }) : t("workspaces")}
      description={t("workspaceInfo")}
      action={
        <button type="button" className={`${secondaryButtonClass} flex items-center gap-1.5`} onClick={() => setEditing(null)}>
          <PlusIcon className="h-4 w-4" />
          {ws("new")}
        </button>
      }
    >
      <div role="table" aria-label={t("workspaces")} data-setting-label={t("workspaces")} className="mt-3 rounded-xl border border-[var(--border)] text-[13px]">
        <div role="row" className={`${columns} border-b border-[var(--border)] py-2.5 pl-4 pr-2 text-[var(--muted)]`}>
          <span role="columnheader">{ws("name")}</span>
          <span role="columnheader">{ws("folder")}</span>
          <span role="columnheader">{ws("access")}</span>
          <span role="columnheader" className="sr-only">
            {ws("actions")}
          </span>
        </div>
        {environments === null ? (
          <ListSkeleton label={t("loadingWorkspaces")} rows={3} className="px-2 py-2" />
        ) : (
          environments.map((environment) => {
            const [main, ...others] = environment.folders;
            return (
              <div key={environment.id} role="row" className={`${columns} items-center border-b border-[var(--border)] py-2 pl-4 pr-2 last:border-b-0`}>
                <div role="cell" className="flex min-w-0 flex-col">
                  <span className="truncate text-sm text-[var(--fg)]">{environment.name}</span>
                  <span className="truncate text-[var(--muted)]">{usedBy(environment)}</span>
                </div>
                <span role="cell" className="truncate text-[var(--muted)]" title={environment.folders.join("\n") || undefined}>
                  {main ?? ws("defaultFolder")}
                  {others.length > 0 && ` +${others.length}`}
                </span>
                <span role="cell" className="truncate text-[var(--muted)]">
                  {accessSummary(environment)}
                </span>
                <div role="cell">
                  <RowMenu environment={environment} onEdit={() => setEditing(environment.id)} onDelete={() => setDeleting(environment)} />
                </div>
              </div>
            );
          })
        )}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-[var(--danger)]">
          {error}
        </p>
      )}
      {editing !== undefined && <EnvironmentDialog environmentId={editing} onSaved={reload} onDeleted={reload} onClose={() => setEditing(undefined)} />}
      {deleting && (
        <ConfirmDialog
          title={ws("deleteNamed", { name: deleting.name })}
          description={whereItsConversationsGo(deleting)}
          onCancel={() => setDeleting(null)}
          onConfirm={() => void remove(deleting)}
        />
      )}
    </SettingsSection>
  );
}
