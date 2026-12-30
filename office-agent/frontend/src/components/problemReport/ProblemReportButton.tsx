import { useState } from "react";
import { secondaryButton } from "../../lib/formStyles";
import { copy } from "../../lib/onboardingCopy";
import { ProblemReportDialog } from "./ProblemReportDialog";
import type { WindowCrash } from "./useProblemReport";

/** Opens the report on the app itself. `check` looks at this computer again, where the screen it is on
 * has not just done so. */
export function ProblemReportButton({ check, crash, className = secondaryButton }: { check: boolean; crash?: WindowCrash; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className={className} onClick={() => setOpen(true)}>
        {copy("reportOpen")}
      </button>
      {open && <ProblemReportDialog check={check} crash={crash} onClose={() => setOpen(false)} />}
    </>
  );
}
