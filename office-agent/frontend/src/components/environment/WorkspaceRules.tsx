import { createContext, useContext, useId, useLayoutEffect, useRef, useState } from "react";
import { formatNumber } from "../../lib/i18n";
import { createPortal } from "react-dom";
import { inputClass, primaryButton, secondaryButton } from "../../lib/formStyles";
import { useServerDraft } from "../../lib/serverDraft";
import { DIALOG_BACKDROP_CLASS } from "../../lib/titleBar";
import {
  ACTIONS, SCOPES, VERDICTS, previewRule, readRule, ruleText as copy, useWorkspaceRules,
  type RuleDraft, type WorkspaceRule,
} from "./workspaceRuleModel";
import { ConfirmDialog } from "../ConfirmDialog";
import { ArrowLeftIcon, BanIcon, ChevronRightIcon, CloseIcon, HelpIcon, PlusIcon, SparkIcon } from "../icons";
import { ModalDialog } from "../ModalDialog";
import { SelectMenu } from "../SelectMenu";
import { ListSkeleton } from "../Skeleton";
import { EnvironmentRow } from "./EnvironmentPages";

type Controller = ReturnType<typeof useWorkspaceRules>;
type SettingsProps = { threadId: string; workspaceName: string; folder: string; onClose: () => void };

const blank: RuleDraft = { action: "", scope: "", path: "", verdict: "ask", description: "" };
const icon = { deny: BanIcon, ask: HelpIcon, allow: SparkIcon };
const actionHint = { Write: "writeHint", Edit: "editHint", MultiEdit: "multiEditHint" } as const;
const hint = "text-[13px] leading-snug text-[var(--muted)]";

function behavior(row: WorkspaceRule) {
  if (/^(Write|Edit|MultiEdit)(\(|$)/.test(row.rule)) return copy(row.verdict);
  if (row.verdict !== "allow" && /^Read(\(|$)/.test(row.rule)) return copy("fileTools", { verdict: row.verdict });
  // Any other tool may never reach the approval step, so say what is set, not what will happen.
  return copy(/^(Read|Grep|Glob)(\(|$)/.test(row.rule) ? "notGated" : "configured", { verdict: row.verdict });
}

type RuleScope = { threadId: string; environment: string; folder: string | null | undefined; ready: boolean };
export const WorkspaceRuleScope = createContext<RuleScope | null>(null);

/** Only the active conversation can grant authority to the existing thread-scoped endpoint. */
export function WorkspaceRulesEntry({ id, name, dirty }: { id: string; name: string; dirty: boolean }) {
  const scope = useContext(WorkspaceRuleScope);
  const active = !!scope?.ready && scope.environment === id && !!scope.folder;
  if (!active || dirty) return <div className="rounded-lg border border-[var(--border)] px-3.5 py-2.5">
    <p className="text-sm font-medium">{copy("title")}</p>
    <p className={hint}>{copy(active ? "saveFirst" : "switchFirst")}</p>
  </div>;
  return <RulesEntry key={JSON.stringify([scope.threadId, scope.environment, scope.folder])}
    threadId={scope.threadId} workspaceName={name} folder={scope.folder!} />;
}

function RulesEntry(props: Omit<SettingsProps, "onClose">) {
  const [open, setOpen] = useState(false);
  return <>
    <EnvironmentRow title={copy("title")} value={copy("settingsHint")} onOpen={() => setOpen(true)} />
    {open && <WorkspaceSettingsDialog {...props} onClose={() => setOpen(false)} />}
  </>;
}

export function WorkspaceSettingsDialog(props: SettingsProps) {
  return <WorkspaceSettings key={props.threadId} {...props} />;
}

function WorkspaceSettings({ threadId, workspaceName, folder, onClose }: SettingsProps) {
  const rules = useWorkspaceRules(threadId);
  const title = useId();
  return createPortal(
    <ModalDialog className={DIALOG_BACKDROP_CLASS} aria-labelledby={title} closedby="none"
      onClick={event => { if (event.target === event.currentTarget && !rules.busy) onClose(); }}
      onKeyDown={event => {
        event.stopPropagation();
        if (event.key === "Escape" && !event.defaultPrevented && !event.nativeEvent.isComposing) {
          event.preventDefault();
          if (!rules.busy) onClose();
        }
      }}>
      <div className="flex h-[min(650px,100%)] w-full max-w-[680px] flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] text-[14.25px] leading-[21px] shadow-[var(--shadow)]">
        <header className="flex shrink-0 items-start gap-2 border-b border-[var(--border)] p-4">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold" id={title}>{copy("title")} {rules.state && <span className="text-sm font-normal text-[var(--muted)]">{formatNumber(rules.state.rules.length)}</span>}</h2>
            <p className="mt-1 truncate font-medium" title={workspaceName}>{workspaceName}</p>
            <p className="truncate text-xs text-[var(--muted)]" title={folder}>{folder}</p>
          </div>
          <button type="button" aria-label={copy("closeRules")} className="flex size-7 items-center justify-center rounded-md hover:bg-[var(--card-bg)]" disabled={rules.busy} onClick={onClose}><CloseIcon className="size-4" /></button>
        </header>
        <section aria-label={copy("title")} className="flex min-h-0 flex-1 flex-col"><WorkspaceRules model={rules} /></section>
      </div>
    </ModalDialog>, document.body,
  );
}

function RuleList({ model, open, add }: { model: Controller; open: (id: string) => void; add: () => void }) {
  const state = model.state!;
  return (
    <>
      <p className="border-b border-[var(--border)] pb-3.5 text-[var(--muted)]">{copy("intro")}</p>
      {state.rules.map(row => {
        const Icon = icon[row.verdict];
        return (
          <button key={row.id} type="button" onClick={() => open(row.id)}
            className="flex w-full items-center gap-3 border-b border-[var(--border)] px-0.5 py-3.5 text-left hover:bg-[var(--card-bg)]">
            <Icon className="size-4 shrink-0 text-[var(--muted)]" />
            <span className="min-w-0 flex-1">
              <span className="mb-0.5 block font-medium">{row.description || row.rule}</span>
              <span className={hint}>{behavior(row)}{row.description && <> · <code>{row.rule}</code></>}</span>
            </span>
            <ChevronRightIcon className="size-3.5 shrink-0 text-[var(--muted)]" />
          </button>
        );
      })}
      {state.editable ? (
        <button type="button" className="mt-2 mb-4 flex items-center gap-2.5 rounded-md px-0.5 py-1.5 hover:bg-[var(--card-bg)]" onClick={add}>
          <PlusIcon className="size-4" />{copy("add")}
        </button>
      ) : <p className="my-4">{copy("readOnly")}</p>}
      <p className={hint}>{copy("shared")}</p>
      <p className={`${hint} mt-1`}>{copy("safety")}</p>
    </>
  );
}

function RuleDetails({ row, model, onBack, edit, remove }: {
  row: WorkspaceRule;
  model: Controller;
  onBack: () => void;
  edit: (draft: RuleDraft) => void;
  remove: () => void;
}) {
  const draft = readRule(row, model.state?.windows);
  const editable = model.state?.editable && row.editable && draft;
  const selectId = useId();
  return (
    <>
      <button type="button" className="flex items-center gap-1 rounded-md py-1 text-[var(--muted)] hover:text-[var(--fg)]" onClick={onBack}>
        <ArrowLeftIcon className="size-4" />{copy("title")}
      </button>
      <h3 className="mt-6 mb-2 text-[15px] font-semibold">{row.description || row.rule}</h3>
      {row.description && <code className="block">{row.rule}</code>}
      {draft?.action && <p className={`${hint} mt-1.5`}>{copy(actionHint[draft.action])}</p>}
      {draft?.scope === "all" && <p className={`${hint} mt-1.5`}>{copy("allHint")}</p>}
      <div className="mt-5 mb-2 flex flex-wrap items-center gap-2">
        {editable ? (
          <>
            <label htmlFor={selectId}>{copy("behavior")}</label>
            <SelectMenu id={selectId} variant="field" triggerClassName="bg-[var(--card-bg)]!" value={row.verdict}
              options={VERDICTS.map(value => ({ value, label: copy(value) }))} disabled={model.busy}
              onChange={verdict => edit({ ...editable, verdict })} />
          </>
        ) : <span>{copy("behavior")} · {behavior(row)}</span>}
      </div>
      <p className={hint}>{row.verdict === "allow" && copy("external") + " "}{copy("safety")}</p>
      <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-5">
        {editable ? (
          <>
            <button type="button" className={secondaryButton} disabled={model.busy} onClick={() => edit(editable)}>{copy("edit")}</button>
            <button type="button" className={secondaryButton} disabled={model.busy} onClick={remove}>{copy("remove")}</button>
          </>
        ) : <p className={hint}>{copy(model.state?.editable ? "legacy" : "readOnly")}</p>}
      </div>
    </>
  );
}

function RuleConditions({ draft, setDraft, windows }: {
  draft: RuleDraft;
  setDraft: (draft: RuleDraft) => void;
  windows: boolean;
}) {
  const actionId = useId();
  const scopeId = useId();
  const pathId = useId();
  const pathError = draft.path && !previewRule({ ...draft, action: "Edit" }, windows);
  return (
    <>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div className="min-w-0">
          <label htmlFor={actionId}>{copy("action")}</label>
          <SelectMenu variant="field" id={actionId} className="mt-1" value={draft.action} placeholder={copy("chooseAction")}
            options={ACTIONS.map(value => ({ value, label: copy(value) }))} onChange={action => setDraft({ ...draft, action })} />
        </div>
        <div className="min-w-0">
          <label htmlFor={scopeId}>{copy("scope")}</label>
          <SelectMenu variant="field" id={scopeId} className="mt-1" value={draft.scope} placeholder={copy("chooseScope")}
            options={SCOPES.map(value => ({ value, label: copy(value) }))} onChange={scope => setDraft({ ...draft, scope, path: "" })} />
        </div>
      </div>
      {draft.action && <p className={`${hint} mt-1.5`}>{copy(actionHint[draft.action])}</p>}
      {draft.scope === "all" ? <p className="mt-2">{copy("allHint")}</p> : draft.scope && <>
        <label className="mt-3 block" htmlFor={pathId}>{copy(draft.scope === "file" ? "filePath" : "folderPath")}</label>
        <input id={pathId} value={draft.path} className={`${inputClass} mt-1`} aria-invalid={!!pathError}
          onChange={event => setDraft({ ...draft, path: event.target.value })} />
        <p className={`${hint} mt-1`}>{copy(pathError ? "pathError" : "pathHint")}{windows && " " + copy("lowercase")}</p>
      </>}
    </>
  );
}

function RuleEditor({ model, row, changes, close }: {
  model: Controller;
  row?: WorkspaceRule;
  changes: ReturnType<typeof useServerDraft>;
  close: () => void;
}) {
  const draft: RuleDraft = JSON.parse(changes.text);
  const setDraft = (next: RuleDraft) => changes.edit(JSON.stringify(next));
  const [discard, setDiscard] = useState(false);
  const titleId = useId();
  const description = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => { description.current?.focus({ preventScroll: true }); }, []);
  const state = model.state!;
  const syntax = previewRule(draft, state.windows);
  const changed = changes.text !== changes.saved;
  const busy = model.busy || changes.status === "saving";
  const conflict = model.error === "changed";
  const duplicate = state.rules.some(rule => rule.id !== row?.id && rule.rule === syntax && rule.verdict === draft.verdict);
  function cancel() {
    if (busy) return;
    if (changed) setDiscard(true);
    else close();
  }
  async function save() {
    if (await changes.save()) close();
  }
  return createPortal(
    <ModalDialog className={DIALOG_BACKDROP_CLASS} aria-labelledby={titleId} closedby="none"
      onClick={event => { if (event.target === event.currentTarget) cancel(); }}
      onKeyDown={event => {
        event.stopPropagation();
        if (event.key === "Escape" && !event.nativeEvent.isComposing) {
          event.preventDefault();
          if (discard) setDiscard(false);
          else cancel();
        }
      }}>
      <div className="max-h-full w-full max-w-[520px] overflow-y-auto rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] p-4 text-[14.25px] leading-[21px] [--muted:#686665] dark:[--muted:#bfbdbc] wrap-anywhere shadow-[var(--shadow)] sm:p-6 sm:pt-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 id={titleId} className="text-lg font-semibold">{copy(row ? "edit" : "add")}</h2>
          <button type="button" aria-label={copy("close")} className="flex size-7 items-center justify-center rounded-md hover:bg-[var(--card-bg)]"
            disabled={busy} onClick={conflict ? model.reload : model.error ? close : cancel}><CloseIcon className="size-4" /></button>
        </div>
        <fieldset disabled={busy} className="min-w-0">
          <label>{copy("description")}
            <textarea ref={description} rows={2} maxLength={500} className={`${inputClass} mt-1 block resize-y bg-[var(--card-bg)]!`} value={draft.description}
              onChange={event => setDraft({ ...draft, description: event.target.value })} />
          </label>
          <p className={`${hint} mt-1`}>{copy("descriptionHint")}</p>
          <RuleConditions draft={draft} setDraft={setDraft} windows={!!state.windows} />
          <div className="mt-3 rounded-lg bg-[var(--card-bg)] px-3 py-2" aria-live="polite">
            {syntax ? <>{copy("preview")} · <code>{syntax}</code></> : <span className={hint}>{copy("missing")}</span>}
          </div>
          <fieldset className="mt-3">
            <legend className="mb-1">{copy("behavior")}</legend>
            {VERDICTS.map(value => (
              <label key={value} className="flex min-h-7 items-center gap-2">
                <input type="radio" name="verdict" value={value} className="size-[18px] accent-[var(--accent)]"
                  checked={draft.verdict === value} onChange={() => setDraft({ ...draft, verdict: value })} />
                {copy(value)}
              </label>
            ))}
          </fieldset>
          <p className={`${hint} mt-2`}>{draft.verdict === "allow" && copy("external") + " "}{copy("safety")}</p>
          {(duplicate || model.error) && <p className="mt-2 text-[var(--danger)]" role="alert">{copy(duplicate ? "duplicate" : model.error!)}</p>}
          <div className="mt-5 flex items-center justify-end gap-2">
            <button type="button" className={secondaryButton} onClick={cancel}>{copy("cancel")}</button>
            {conflict
              ? <button type="button" className={primaryButton} onClick={model.reload}>{copy("reopen")}</button>
              : <button type="button" className={primaryButton} disabled={!syntax || !changed || duplicate || busy} onClick={save}>{copy("save")}</button>}
          </div>
        </fieldset>
      </div>
      {discard && <ConfirmDialog title={copy("confirmDiscard")} description={copy("discardHint")}
        confirmLabel={copy("discard")} cancelLabel={copy("cancel")} onCancel={() => setDiscard(false)} onConfirm={() => { changes.revert(); close(); }} />}
    </ModalDialog>,
    document.body,
  );
}

function WorkspaceRules({ model }: { model: Controller }) {
  if (!model.state) return model.error ? (
    <div role="alert" className="space-y-3 p-4">
      <p>{copy(model.error)}</p>
      <button type="button" className={secondaryButton} onClick={model.reload}>{copy("retry")}</button>
    </div>
  ) : <ListSkeleton label={copy("loading")} className="p-4" />;
  return <RulesPage key={model.state.workspace} model={model} />;
}

function RulesPage({ model }: { model: Controller }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const pane = useRef<HTMLDivElement>(null);
  const state = model.state!;
  const row = state.rules.find(rule => rule.id === selected);
  // A fresh revision may include other people's changes. Carry only this rule's
  // fields to the new view, never the stale list or its version.
  const changes = useServerDraft(`workspace-rule:${state.workspace}:${selected ?? "new"}`, {
    read: async () => JSON.stringify(row ? readRule(row, state.windows) : blank),
    write: async text => {
      if (!await model.change(selected, JSON.parse(text))) throw new Error(copy("failed"));
      return selected ? text : JSON.stringify(blank);
    },
  }, state.revision);
  useLayoutEffect(() => {
    if (document.activeElement === document.body && !editing && !removing)
      pane.current?.querySelector("button")?.focus({ preventScroll: true });
  }, [selected, editing, removing]);
  function open(id: string | null) {
    model.clearError();
    setSelected(id);
  }
  function edit(value: RuleDraft) {
    if (!changes.ready) return;
    model.clearError();
    if (row && value.verdict !== row.verdict) {
      const draft: RuleDraft = JSON.parse(changes.text);
      changes.edit(JSON.stringify({ ...draft, verdict: value.verdict }));
    }
    setEditing(true);
  }
  function close() {
    model.clearError();
    setEditing(false);
  }
  async function remove() {
    setRemoving(false);
    if (row && await model.change(row.id)) open(null);
  }
  return (
    <div ref={pane} key={selected} className="min-h-0 flex-1 overflow-y-auto px-3.5 pt-4 pb-5 wrap-anywhere sm:pr-5"
      onKeyDown={event => {
        if (event.key !== "Escape" || !row || event.nativeEvent.isComposing) return;
        event.preventDefault();
        event.stopPropagation();
        if (removing) setRemoving(false);
        else if (!model.busy) open(null);
      }}>
      {!editing && model.error && <p role="alert" className="mb-3 text-[var(--danger)]">{copy(model.error)}</p>}
      {row ? <RuleDetails row={row} model={model} onBack={() => open(null)} edit={edit} remove={() => setRemoving(true)} />
        : <RuleList model={model} open={open} add={() => edit(blank)} />}
      {editing && <RuleEditor model={model} row={row} changes={changes} close={close} />}
      {removing && row && <ConfirmDialog title={copy("confirmRemove")} description={
        <span className="block wrap-anywhere">{copy(row.verdict)} · <code>{row.rule}</code>
          <span className="mt-2 block">{copy("removeHint")}</span>
        </span>} confirmLabel={copy("remove")} cancelLabel={copy("cancel")} onCancel={() => setRemoving(false)} onConfirm={remove} />}
    </div>
  );
}
