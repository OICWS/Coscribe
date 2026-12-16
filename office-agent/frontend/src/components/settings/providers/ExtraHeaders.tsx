import { useState } from "react";
import { ChevronRightIcon, PlusIcon, TrashIcon } from "../../icons";
import { fieldClass, secondaryButtonClass } from "../SettingRow";
import { isOpenCodeGo, type ProviderHeader } from "./catalog";

/** A custom provider's extra request headers, folded away under Advanced because most
 * services need none. Open from the start when some are saved, so they aren't hidden. */
export function ExtraHeaders({
  baseUrl,
  headers,
  onChange,
}: {
  baseUrl: string;
  headers: ProviderHeader[];
  onChange: (headers: ProviderHeader[]) => void;
}) {
  // Only the first render decides, so removing the last header doesn't fold the section away.
  const [openAtFirst] = useState(headers.length > 0);
  const setRow = (index: number, row: Partial<ProviderHeader>) =>
    onChange(headers.map((h, i) => (i === index ? { ...h, ...row } : h)));
  return (
    <details className="group" open={openAtFirst}>
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1 text-[15px] text-[var(--muted)] hover:text-[var(--fg)]">
        <ChevronRightIcon className="h-4 w-4 group-open:rotate-90" />
        Advanced
      </summary>
      <div className="mt-3 flex flex-col gap-3">
        <div>
          <div className="text-[13px] text-[var(--muted)]">Extra request headers</div>
          <p className="mt-1 text-[13px] text-[var(--muted)]">
            Sent with every request to this provider. Write {"{session_id}"} in a value for an id that stays the same
            within a conversation and holds nothing about you. Values are saved as plain text, so don't put an API key
            here.
          </p>
          {isOpenCodeGo(baseUrl) && (
            <p className="mt-1 text-[13px] text-[var(--muted)]">
              OpenCode Go needs x-opencode-session. Coscribe sends it for you.
            </p>
          )}
        </div>
        {headers.map((header, index) => (
          <div key={index} className="flex items-center gap-2">
            <input
              aria-label={`Header ${index + 1} name`}
              className={`${fieldClass} w-48`}
              placeholder="Name"
              value={header.name}
              onChange={(e) => setRow(index, { name: e.target.value })}
            />
            <input
              aria-label={`Header ${index + 1} value`}
              className={`${fieldClass} min-w-0 flex-1`}
              placeholder="Value"
              value={header.value}
              onChange={(e) => setRow(index, { value: e.target.value })}
            />
            <button
              type="button"
              className="rounded-md p-2 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
              aria-label={`Remove header ${index + 1}`}
              title="Remove"
              onClick={() => onChange(headers.filter((_, i) => i !== index))}
            >
              <TrashIcon className="h-4 w-4" />
            </button>
          </div>
        ))}
        <button
          type="button"
          className={`${secondaryButtonClass} flex w-fit items-center gap-1.5`}
          onClick={() => onChange([...headers, { name: "", value: "" }])}
        >
          <PlusIcon className="h-4 w-4" /> Add header
        </button>
      </div>
    </details>
  );
}
