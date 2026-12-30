import { cx } from "../../../lib/connectionsCopy";
import { CheckIcon } from "../../icons";
import type { ConnectorRow } from "./types";

export function StatusCell({ row, pending }: { row: ConnectorRow; pending: boolean }) {
  const info = row.serverInfo;
  if (pending) {
    return <span className="running-wave-ring rounded-md px-2.5 py-1 text-sm">{cx("busy")}</span>;
  }
  if (info?.connected) return <CheckIcon aria-label={cx("connected")} className="h-4 w-4" />;
  if (info?.secret_error) {
    return (
      <span className="text-sm text-[var(--danger)]" title={info.secret_error}>
        {cx("problem")}
      </span>
    );
  }
  if (info?.signin) return <span className="text-sm text-[var(--muted)]">{cx("pending")}</span>;
  if (info?.auth === "oauth") return <span className="text-sm text-[var(--danger)]">{cx("signin")}</span>;
  return <span className="text-sm text-[var(--danger)]">{cx("notConnected")}</span>;
}
