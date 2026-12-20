import { cap } from "../../lib/capabilitiesCopy";
import { adv } from "../../lib/advancedCopy";
import { t } from "../../lib/i18n";
import { useEffect, useState } from "react";
import {
  getCapabilityFolders,
  getNodeEnvPackages,
  getScriptEnvPackages,
  installNodeEnvPackage,
  installScriptEnvPackage,
  removeNodeEnvPackage,
  removeScriptEnvPackage,
} from "../../lib/rest";
import type { useCodeStatus } from "../../lib/useCodeStatus";
import { useLibreOffice } from "../../lib/useLibreOffice";
import type { CapabilityFolders } from "../../types/settings";
import { PackageListSection } from "./PackageListSection";
import { PythonInterpreterDialog } from "./PythonInterpreterDialog";
import { SettingsDialog } from "./SettingsDialog";
import { secondaryButtonClass, SettingRow, SettingRows, SettingsSection } from "./SettingRow";

function megabytes(bytes: number): string {
  return adv("mb", { name: Math.round(bytes / 1_000_000) });
}

const pathClass = "mt-1 block break-all font-mono text-xs";
const problemClass = "mt-1 block text-[var(--danger)]";

function LibreOfficeRow({ active }: { active: boolean }) {
  const libreOffice = useLibreOffice(active);
  const office = libreOffice.status;
  let text = adv("check");
  if (office) {
    if (office.working)
      text = adv("gettingReady", { name: office.step === "download" && office.total > 0 ? `… ${Math.round((office.done / office.total) * 100)}%` : "…" });
    else if (office.found) text = adv("found", { name: office.version ?? "", detail: office.source === "system" ? adv("installed") : adv("downloaded") });
    else if (office.offer) text = adv("downloadSize", { name: megabytes(office.offer.download_bytes), detail: megabytes(office.offer.installed_bytes) });
    else text = adv("unavailable");
  }
  let control = null;
  if (office && !office.found && office.offer) {
    control = (
      <button type="button" className={secondaryButtonClass} disabled={office.working} onClick={() => void libreOffice.download()}>
        {adv("download")}
      </button>
    );
  } else if (office?.found && office.source === "own") {
    control = (
      <button type="button" className={secondaryButtonClass} onClick={() => void libreOffice.remove()}>
        {adv("remove")}
      </button>
    );
  }
  return (
    <SettingRow
      label={t("libreOffice")}
      description={
        <>
          {adv("officeHint")} {text}
          {office?.found && office.path && <span className={pathClass}>{office.path}</span>}
          {(libreOffice.error || office?.problem) && <span className={problemClass}>{libreOffice.error ?? office?.problem}</span>}
        </>
      }
      control={control}
    />
  );
}

/** Codex is downloaded, updated and removed only from here: a pin that moved past the version
 * on disk offers an update, and never fetches it unasked. */
function CodexRow({ code, folder, runsSandbox }: { code: ReturnType<typeof useCodeStatus>; folder?: string; runsSandbox: boolean }) {
  const status = code.status;
  const older = status?.older ?? [];
  const update = Boolean(status && !status.installed && status.size !== null && older.length > 0);
  const size = status?.size == null ? "" : megabytes(status.size);
  let text = adv("check");
  if (status) {
    if (code.preparing) text = status.progress === null ? adv("preparing") : adv("progress", { name: Math.round(status.progress * 100) });
    else if (status.installed)
      text = adv("installedVersion", { name: status.version, detail: size ? adv("onDisk", { name: size }) : "", total: older.length > 0 ? adv("older") : "" });
    else if (status.size === null) text = adv("unsupported");
    else if (update) text = adv("updateHint", { name: older.map((old) => old.version).join(", "), detail: status.version, total: size });
    else text = adv("sizeHint", { name: size });
  }
  return (
    <SettingRow
      label={t("codex")}
      description={
        <>
          {adv("agent")}{runsSandbox ? adv("sandbox") : ""}{adv("period")} {text}
          {status?.installed && folder && <span className={pathClass}>{folder}</span>}
          {code.error && <span className={problemClass}>{code.error}</span>}
        </>
      }
      control={
        status && (status.installed || status.size !== null) ? (
          <button type="button" className={secondaryButtonClass} disabled={code.preparing} onClick={() => void (status.installed ? code.remove() : code.install())}>
            {status.installed ? adv("remove") : update ? adv("update", { name: status.version }) : adv("download")}
          </button>
        ) : null
      }
    />
  );
}

function PackagesDialog({ folders, onClose }: { folders: CapabilityFolders | null; onClose: () => void }) {
  return (
    <SettingsDialog
      title={adv("packages")}
      description={adv("packagesHint")}
      onClose={onClose}
    >
      <div className="[&>:first-child]:pt-0">
        <PackageListSection
          title={adv("pythonPackages")}
          description={folders ? adv("savedIn", { name: folders.python_packages }) : ""}
          placeholder={adv("libraryName")}
          emptyStateText="None yet -- scripts can use Python's standard library only."
          active
          getPackages={getScriptEnvPackages}
          installPackage={installScriptEnvPackage}
          removePackage={removeScriptEnvPackage}
        />
        <PackageListSection
          title={adv("nodePackages")}
          description={adv("nodeHint", { name: folders ? ` ${adv("savedIn", { name: folders.node_packages })}` : "" })}
          placeholder={adv("packageName")}
          emptyStateText="None added beyond pptxgenjs."
          active
          getPackages={getNodeEnvPackages}
          installPackage={installNodeEnvPackage}
          removePackage={removeNodeEnvPackage}
        />
      </div>
    </SettingsDialog>
  );
}

interface AdvancedSectionProps {
  active: boolean;
  code: ReturnType<typeof useCodeStatus>;
  /** False where the sandbox ships with the app, so Codex is only for Code. */
  codexRunsSandbox: boolean;
}

/** What few people touch: which Python and packages scripts get, and the two large optional
 * downloads, each fetched, updated and removed only when the person asks. */
export function AdvancedSection({ active, code, codexRunsSandbox }: AdvancedSectionProps) {
  const [open, setOpen] = useState<"python" | "packages" | null>(null);
  const [folders, setFolders] = useState<CapabilityFolders | null>(null);
  useEffect(() => {
    if (active) getCapabilityFolders().then(setFolders, () => setFolders(null));
  }, [active]);
  const opener = (name: "python" | "packages", label: string) => (
    <button type="button" className={secondaryButtonClass} aria-haspopup="dialog" onClick={() => setOpen(name)}>
      {label}
    </button>
  );
  return (
    <SettingsSection title={adv("title")} description={adv("description")}>
      <SettingRows>
        <SettingRow
          label={t("python")}
          description={adv("pick")}
          control={opener("python", adv("choose"))}
        />
        <SettingRow
          label={t("packages")}
          description={adv("packagesHint")}
          control={opener("packages", cap("manage"))}
        />
        <LibreOfficeRow active={active} />
        <CodexRow code={code} folder={folders?.codex} runsSandbox={codexRunsSandbox} />
      </SettingRows>
      {open === "python" && <PythonInterpreterDialog onClose={() => setOpen(null)} />}
      {open === "packages" && <PackagesDialog folders={folders} onClose={() => setOpen(null)} />}
    </SettingsSection>
  );
}
