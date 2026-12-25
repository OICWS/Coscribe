import { greet } from "../../lib/greetings";
import { Skeleton, SkeletonBar } from "../Skeleton";

/** A conversation: the user's bubbles on the right, replies as lines of text, as ChatLog lays them out. */
export function ConversationSkeleton() {
  return (
    <Skeleton testId="conversation-skeleton" className="flex-1 overflow-hidden">
      <div className="mx-auto flex w-full max-w-[880px] flex-col gap-6 px-4 py-4">
        {TURNS.map((turn, t) => (
          <div key={t} className="flex flex-col gap-3">
            <SkeletonBar className={`h-9 self-end rounded-2xl ${turn.ask}`} />
            <div className="flex flex-col gap-2">
              {turn.reply.map((width, i) => <SkeletonBar key={i} className={`h-3.5 ${width}`} />)}
            </div>
          </div>
        ))}
      </div>
    </Skeleton>
  );
}

const TURNS = [
  { ask: "w-2/5", reply: ["w-full", "w-11/12", "w-3/5"] },
  { ask: "w-1/4", reply: ["w-5/6", "w-full", "w-full", "w-2/5"] },
];

/** Above a running turn's rows that came before the history they belong under. */
export function HistoryLoading() {
  return <Skeleton testId="history-loading" className="self-center text-xs text-[var(--muted)]">{greet("connecting")}</Skeleton>;
}
