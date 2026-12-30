import { cx } from "../../../lib/connectionsCopy";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getSecrets } from "../../../lib/rest";
import type { ConnectorDraft } from "../../../types/plugins";
import type { SecretInfo } from "../../../types/settings";
import { CloseIcon } from "../../icons";
import { fieldClass, primaryButtonClass, secondaryButtonClass } from "../SettingRow";
import { insertAtCaret, parseEnvLines, parseHeaderLines, secretProblems } from "./helpers";
import { SecretPicker } from "./SecretPicker";
import type { LocalServerArgs, RemoteServerArgs } from "./types";
import { DIALOG_INSET_CLASS } from "../../../lib/titleBar";

// Preserve arguments containing spaces or empty strings without interpreting shell syntax.
function argumentList(text: string, asJson: boolean): string[] | null {
  if (!asJson) return text.split(/\s+/).filter(Boolean);
  try {
    const values: unknown = JSON.parse(text);
    if (Array.isArray(values) && values.every((v) => typeof v === "string")) return values;
  } catch {
    // Keep the form editable while a list is incomplete.
  }
  return null;
}

function useConnectorSecrets() {
  const [secrets, setSecrets] = useState<SecretInfo[]>([]);
  useEffect(() => {
    getSecrets()
      .then((res) => setSecrets(res.secrets))
      .catch(() => {});
  }, []);
  return secrets;
}

/** Name plus an MCP server URL, or a local command for a server that runs
 * on this computer. */
export function AddCustomConnectorDialog({
  existing,
  initial,
  onClose,
  onAdd,
}: {
  existing: string[];
  initial?: ConnectorDraft;
  onClose: () => void;
  onAdd: (name: string, server: LocalServerArgs | RemoteServerArgs) => void;
}) {
  const [local, setLocal] = useState(!!initial?.command);
  const [name, setName] = useState(initial?.name ?? "");
  const [serverUrl, setServerUrl] = useState(initial?.server_url ?? "");
  const [command, setCommand] = useState(initial?.command ?? "");
  const asJson = initial?.args?.some((arg) => !arg || /\s/.test(arg)) ?? false;
  const [args, setArgs] = useState(() => asJson ? JSON.stringify(initial?.args) : initial?.args?.join(" ") ?? "");
  const parsed = argumentList(args, asJson);
  const [env, setEnv] = useState("");
  const [headers, setHeaders] = useState("");
  const secrets = useConnectorSecrets();
  const envRef = useRef<HTMLTextAreaElement>(null);
  const headersRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const trimmedName = name.trim();
  const nameTaken = existing.includes(trimmedName);
  const urlOk = /^https?:\/\/\S+$/i.test(serverUrl.trim());
  const ready = trimmedName !== "" && !nameTaken && (local ? command.trim() !== "" && parsed !== null : urlOk);
  let serverHost: string | null = null;
  try {
    serverHost = urlOk ? new URL(serverUrl.trim()).hostname : null;
  } catch {
    serverHost = null;
  }
  // A header goes to this server only, so its secrets must be allowed for the
  // host; an env value goes to the local command, which has no host.
  const problems = local ? secretProblems(env, secrets, null) : secretProblems(headers, secrets, serverHost);

  const submit = () => {
    if (!ready) return;
    onAdd(
      trimmedName,
      local
        ? { command: command.trim(), args: parsed ?? [], env: parseEnvLines(env) }
        : { server_url: serverUrl.trim(), ...(headers.trim() ? { headers: parseHeaderLines(headers) } : {}) },
    );
  };

  const hint = "mt-1.5 text-[13px] text-[var(--muted)]";
  return createPortal(
    <div
      className={`fixed inset-0 z-[60] flex items-center justify-center bg-black/40 ${DIALOG_INSET_CLASS}`}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-connector-title"
        className="flex w-[min(640px,100vw-2rem)] flex-col gap-5 rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] p-7 shadow-[var(--shadow)]"
      >
        <div className="flex items-start gap-4">
          <h2 id="add-connector-title" className="flex-1 text-2xl font-semibold">
            {cx("customAdd")}
          </h2>
          <button
            type="button"
            aria-label={cx("close")}
            className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
            onClick={onClose}
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>
        <p className="-mt-2 text-[15px] text-[var(--muted)]">{cx("intro")}</p>

        <div>
          <input
            aria-label={cx("name")}
            autoFocus
            className={`${fieldClass} h-10 w-full`}
            placeholder={cx("name")}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <p className={hint}>{nameTaken ? cx("duplicate") : cx("display")}</p>
        </div>

        {local ? (
          <div className="flex flex-col gap-3">
            <input
              aria-label={cx("command")}
              className={`${fieldClass} h-10 w-full font-mono text-[13px]`}
              placeholder={cx("commandExample")}
              value={command}
              onChange={(e) => setCommand(e.target.value)}
            />
            <input
              aria-label={cx("args")}
              aria-invalid={parsed === null}
              className={`${fieldClass} h-10 w-full font-mono text-[13px]`}
              placeholder={cx(asJson ? "argsJson" : "argsHint")}
              value={args}
              onChange={(e) => setArgs(e.target.value)}
            />
            {parsed === null && <p role="alert" className="text-sm text-[var(--danger)]">{cx("argsJson")}</p>}
            <textarea
              ref={envRef}
              aria-label={cx("env")}
              className={`${fieldClass} h-auto min-h-20 w-full py-2 font-mono text-[13px]`}
              placeholder={cx("envHint")}
              value={env}
              onChange={(e) => setEnv(e.target.value)}
            />
            <SecretPicker secrets={secrets} onPick={(p) => setEnv(insertAtCaret(envRef.current, env, p))} />
            <p className="text-[13px] text-[var(--muted)]">{cx("localHint")}</p>
          </div>
        ) : (
          <div>
            <input
              aria-label={cx("url")}
              className={`${fieldClass} h-10 w-full`}
              placeholder={cx("url")}
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
            />
            <p className={hint}>
              {cx("example")}
            </p>
            <textarea
              ref={headersRef}
              aria-label={cx("headers")}
              className={`${fieldClass} mt-3 h-auto min-h-16 w-full py-2 font-mono text-[13px]`}
              placeholder={cx("headersHint")}
              value={headers}
              onChange={(e) => setHeaders(e.target.value)}
            />
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <SecretPicker
                secrets={secrets}
                onPick={(p) => setHeaders(insertAtCaret(headersRef.current, headers, p))}
              />
              <span className="text-[13px] text-[var(--muted)]">
                {cx("allowed")}
              </span>
            </div>
          </div>
        )}
        {problems.length > 0 && (
          <p role="alert" className="-mt-2 text-sm text-[var(--danger)]">
            {problems.join(" ")}
          </p>
        )}
        <button
          type="button"
          className="-mt-2 w-fit text-sm text-[var(--accent)] hover:underline"
          onClick={() => setLocal((v) => !v)}
        >
          {local ? cx("useUrl") : cx("useCommand")}
        </button>

        <p className="text-[15px] text-[var(--muted)]">
          {cx("warning")}
        </p>

        <div className="flex justify-end gap-2">
          <button type="button" className={secondaryButtonClass} onClick={onClose}>
            {cx("cancel")}
          </button>
          <button type="button" className={primaryButtonClass} disabled={!ready} onClick={submit}>
            {cx("continue")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
