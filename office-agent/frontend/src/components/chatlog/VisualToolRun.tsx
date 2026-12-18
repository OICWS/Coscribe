import { Fragment } from "react";
import { isFailedTaskUpdate } from "../../lib/taskCard";
import { groupHasPendingApproval, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { onlyPendingApprovals } from "../../lib/simpleView";
import type { ApprovalScope } from "../../types/session";
import type { PptxShapeCapture } from "../PptxShapeOverlay";
import { ChatCharts, showsChartCard } from "./ChatCharts";
import { InteractiveVisuals, showsVisualCard } from "./InteractiveVisuals";
import { BlockedWriteCards } from "./SimpleView";
import { ToolRunGroupView } from "./ToolRuns";

const showsCard = (item: ToolRunGroup["items"][number]) => showsChartCard(item) || showsVisualCard(item);

export function VisualToolRun({ group, simple, live, onApprove, onPptxShapePicked }: {
  group: ToolRunGroup;
  simple: boolean;
  live: boolean;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const calls = { ...group, items: group.items.filter((item) => !showsCard(item)) };
  const compact = simple && !(calls.items.length === 1 && isFailedTaskUpdate(calls.items[0]));
  return <>
    {compact && !groupHasPendingApproval(calls)
      ? <BlockedWriteCards group={calls} />
      : calls.items.length > 0 && <ToolRunGroupView group={compact ? onlyPendingApprovals(calls) : calls}
        live={live} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />}
    {group.items.filter(showsCard).map((item) => <Fragment key={item.id}>
      <ChatCharts items={[item]} />
      <InteractiveVisuals items={[item]} />
    </Fragment>)}
  </>;
}
