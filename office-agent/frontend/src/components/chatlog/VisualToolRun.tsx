import { groupHasPendingApproval, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { onlyPendingApprovals } from "../../lib/simpleView";
import type { ApprovalScope } from "../../types/session";
import type { PptxShapeCapture } from "../PptxShapeOverlay";
import { InteractiveVisuals } from "./InteractiveVisuals";
import { BlockedWriteCards } from "./SimpleView";
import { ToolRunGroupView } from "./ToolRuns";

export function VisualToolRun({ group, simple, live, onApprove, onPptxShapePicked }: {
  group: ToolRunGroup;
  simple: boolean;
  live: boolean;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const calls = { ...group, items: group.items.filter((item) =>
    item.toolName !== "ShowInteractiveVisual" || item.result === undefined || item.isError) };
  return <>
    {simple && !groupHasPendingApproval(calls)
      ? <BlockedWriteCards group={calls} />
      : calls.items.length > 0 && <ToolRunGroupView group={simple ? onlyPendingApprovals(calls) : calls}
        live={live} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />}
    <InteractiveVisuals items={group.items} />
  </>;
}
