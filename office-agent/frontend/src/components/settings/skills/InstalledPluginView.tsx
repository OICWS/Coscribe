import { useEffect, useRef, useState } from "react";
import { uploadCreationKey } from "./createdPlugins";
import { sk } from "../../../lib/skillsCopy";
import { cx } from "../../../lib/connectionsCopy";
import { primaryButtonClass } from "../SettingRow";
import { ConnectorIcon } from "../ConnectorIcon";
import { getConnectorDraft } from "../../../lib/pluginRest";
import type { ConnectorDraft, PluginComponent, SkillInfo } from "../../../types/plugins";
import { ToggleSwitch } from "../../ToggleSwitch";
import { skillSource, canToggle, hasConnector, isBuiltin, shortDate, tabClass, type ListEntry } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { PluginHeader, Requirements } from "./PluginHeader";
import type { ConnectorRow } from "../connectors/types";
import { ComponentGroups } from "./ComponentGroups";
import { PackageContents } from "./PackageContents";

type PluginEntry = Extract<ListEntry, { kind: "plugin" }>;

export function InstalledPluginView({ entry, backLabel, onBack, connectors, onConnector, onCustom, onOpenSkill, onToggle, onRemove }: {
  entry: PluginEntry;
  connectors: ConnectorRow[];
  onCustom: (draft: ConnectorDraft) => void;
  onConnector: (name: string, catalog?: boolean) => void;
  backLabel: string;
  onBack: () => void;
  onOpenSkill: (skill: SkillInfo) => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const { info, skills } = entry;
  const editable = canToggle(entry);
  const componentAccess = hasConnector(info) ? "declaration" : "unsupportedComponents";
  const [declaration, setDeclaration] = useState<PluginComponent>();
  const request = useRef<AbortController | null>(null);
  const [setupError, setSetupError] = useState(false);
  useEffect(() => () => request.current?.abort(), [info.source_id]);

  const openDeclaration = async (part: PluginComponent) => {
    request.current?.abort();
    setSetupError(false);
    if (part.catalog) return onConnector(part.catalog, true);
    if (!part.setup || !info.source_id) return setDeclaration(part);
    const controller = new AbortController();
    request.current = controller;
    try {
      const draft = await getConnectorDraft(info.source_id, part, controller.signal);
      if (!controller.signal.aborted) onCustom(draft);
    } catch {
      if (!controller.signal.aborted) setSetupError(true);
    }
  };

  const [initial, setInitial] = useState<string>();
  const [files, setFiles] = useState(false);
  const openFile = (path: string) => { setDeclaration(undefined); setInitial(path); setFiles(true); };
  if (declaration) return (
    <div className="flex flex-col gap-5">
      <PluginHeader name={declaration.name} source={sk(`kind_${declaration.kind}`)}
        onBack={() => setDeclaration(undefined)} backLabel={info.name}
        icon={<ConnectorIcon name={declaration.name} title={declaration.name} size="md" />} />
      {declaration.description && <p className="break-words text-sm">{declaration.description}</p>}
      <p className="text-sm text-[var(--muted)]">{sk("connectorSetup")}</p>
      {declaration.path && <button type="button" onClick={() => openFile(declaration.path!)}
        className="w-fit break-all text-left text-sm text-[var(--accent)] underline">{declaration.path}</button>}
      <button type="button" className={`${primaryButtonClass} w-fit`} onClick={() => onCustom({ name: declaration.name })}>{cx("customAdd")}</button>
    </div>
  );
  return (
    <div className="@container flex flex-col gap-5">
      <PluginHeader name={info.name} source={skillSource(info)} onBack={onBack} backLabel={backLabel} icon={<SkillBadge large />}>
        {editable && <ToggleSwitch on={entry.enabled} onClick={onToggle} label={entry.enabled ? sk("disable") : sk("enable")} />}
        <SkillMenu creationKey={uploadCreationKey(info)} label={info.name} enabled={entry.enabled} removable={!isBuiltin(entry)} plugin sourceId={info.source_id}
          onToggle={editable ? onToggle : undefined} onRemove={onRemove} />
      </PluginHeader>
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(!files)} aria-pressed={!files} onClick={() => setFiles(false)}>{sk("overview")}</button>
        {info.source_id && <button type="button" className={tabClass(files)} aria-pressed={files} onClick={() => setFiles(true)}>{sk("contents")}</button>}
      </div>
      {files && info.source_id ? <PackageContents initial={initial} name={info.name} sourceId={info.source_id} /> : (
        <div className="grid grid-cols-1 gap-6 @2xl:grid-cols-[minmax(0,1fr)_12rem]">
          <div className="flex min-w-0 flex-col gap-5 text-sm leading-relaxed [overflow-wrap:anywhere]">
            {info.description && <p className="text-[15px]">{info.description}</p>}
            {setupError && <p role="alert" className="text-[var(--danger)]">{sk("connectionError")}</p>}
            <ComponentGroups onDeclaration={openDeclaration} onFile={openFile} items={info.components} connectors={connectors} onConnector={onConnector} skills={skills} onSkill={onOpenSkill} />
            {info.tools.length > 0 && <p>{sk("builtInTools", { count: info.tools.length, tools: info.tools.join(", ") })}</p>}
            {info.unused.includes("LSP servers") && <p className="text-[var(--muted)]">LSP · {sk("notSupported")}</p>}
          </div>
          <aside className="flex min-w-0 flex-col gap-4 text-sm [overflow-wrap:anywhere]">
            <div>
              <h3 className="mb-1 font-semibold">{sk("about")}</h3>
              {info.author && <p>{sk("author", { name: info.author })}</p>}
              {info.version && <p>{sk("version", { name: info.version })}</p>}
              {info.license && <p>{sk("licenseName", { name: info.license })}</p>}
              {entry.updated && <p>{shortDate(entry.updated)}</p>}
              {info.source_repo && <p className="text-[var(--muted)]">{info.source_repo}</p>}
            </div>
            <div>
              <h3 className="mb-1 font-semibold">{sk("permissions")}</h3>
              <p className="leading-relaxed text-[var(--muted)]">
                {sk(skills.length ? "skillAccess" : componentAccess)}
              </p>
            </div>
            <Requirements items={info.requirements} />
          </aside>
        </div>
      )}
    </div>
  );
}
