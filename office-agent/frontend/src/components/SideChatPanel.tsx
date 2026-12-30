import { chat } from "../lib/chatCopy";
import {
  lazy,
  Suspense,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { askSideQuestion, type SideChatMessage } from "../lib/rest";
import { useDockPanel } from "./dock";
import { ArrowUpIcon, EyeIcon, MessagesIcon } from "./icons";

const Markdown = lazy(() =>
  import("./Markdown").then((m) => ({ default: m.Markdown })),
);

/** A temporary conversation beside the current one. Its messages live only in this component:
 * closing the panel, another conversation or a reload drops them, because the answers were read
 * against the conversation as it was then. */
export function SideChatPanel({ threadId, onUnreadChange }: {
  threadId: string;
  onUnreadChange?: (unread: boolean) => void;
}) {
  const dock = useDockPanel();
  const [messages, setMessages] = useState<SideChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const alive = useRef(true);
  const last = messages.at(-1);
  const seen = useRef<SideChatMessage | string | undefined>(undefined);

  useEffect(() => {
    const latest = error ?? last;
    if (!dock.hidden && latest !== seen.current) {
      log.current?.scrollTo({ top: log.current.scrollHeight });
      seen.current = latest;
    }
    onUnreadChange?.(dock.hidden && last?.role === "assistant" && last !== seen.current);
  }, [last, error, dock.hidden, onUnreadChange]);

  useEffect(() => {
    alive.current = true;
    box.current?.focus();
    return () => {
      alive.current = false;
      onUnreadChange?.(false);
    };
  }, [onUnreadChange]);

  const send = async () => {
    const text = draft.trim();
    if (!text || waiting) return;
    const asked: SideChatMessage[] = [...messages, { role: "user", text }];
    setDraft("");
    setError(null);
    setMessages(asked);
    setWaiting(true);
    const result = await askSideQuestion(threadId, asked);
    if (!alive.current) return;
    setWaiting(false);
    if ("error" in result) {
      // Taken back into the box: left in the list, a refused message would go out with every next one.
      setError(result.error);
      setMessages(messages);
      setDraft((now) => (now.trim() ? `${text}\n\n${now}` : text));
    } else setMessages([...asked, { role: "assistant", text: result.text }]);
  };

  return (
    <div className={`flex h-full min-h-0 flex-col ${dock.tabbed ? "pt-3" : ""}`}>
      <div
        hidden={dock.tabbed}
        className="flex h-12 shrink-0 items-center gap-2 px-3"
        {...dock.headerProps}
      >
        <span className="min-w-0 flex-1 truncate px-1 text-[15px]">
          {chat("sideChat")}
        </span>
        {dock.controls}
      </div>
      <p className="mx-3 mb-1 flex items-center gap-1.5 rounded-lg bg-[var(--card-bg)] px-3 py-2 text-[13px] leading-5 text-[var(--muted)]">
        <EyeIcon className="h-3.5 w-3.5 shrink-0" />
        {chat("sideInfo")}
      </p>
      <SideLog
        logRef={log}
        messages={messages}
        waiting={waiting}
        error={error}
      />
      <SideComposer
        boxRef={box}
        draft={draft}
        setDraft={setDraft}
        canSend={Boolean(draft.trim()) && !waiting}
        onSend={() => void send()}
      />
    </div>
  );
}

function SideLog({
  logRef,
  messages,
  waiting,
  error,
}: {
  logRef: RefObject<HTMLDivElement | null>;
  messages: SideChatMessage[];
  waiting: boolean;
  error: string | null;
}) {
  return (
    <div ref={logRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
      {messages.length === 0 && !error ? (
        <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
          <MessagesIcon className="h-6 w-6 text-[var(--muted)]" />
          <p className="text-[15px]">{chat("askHere")}</p>
          <p className="text-[13px] text-[var(--muted)]">
            {chat("sideScope")}
          </p>
        </div>
      ) : (
        <div className="chat-text flex flex-col gap-3 [overflow-wrap:anywhere]">
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div
                key={i}
                className="ml-auto max-w-[88%] whitespace-pre-wrap rounded-2xl bg-[var(--user-bubble)] px-3.5 py-2 text-[var(--user-bubble-fg)]"
              >
                {m.text}
              </div>
            ) : (
              <div key={i} className="chat-text py-0.5 text-[var(--agent-bubble-fg)]">
                <Suspense
                  fallback={<p className="whitespace-pre-wrap">{m.text}</p>}
                >
                  <Markdown text={m.text} />
                </Suspense>
              </div>
            ),
          )}
          {waiting && (
            <p className="text-[13px] text-[var(--muted)] motion-safe:animate-pulse">
              {chat("thinking")}
            </p>
          )}
          {error && (
            <p role="alert" className="text-[13px] text-[var(--danger)]">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function SideComposer({
  boxRef,
  draft,
  setDraft,
  canSend,
  onSend,
}: {
  boxRef: RefObject<HTMLTextAreaElement | null>;
  draft: string;
  setDraft: (text: string) => void;
  canSend: boolean;
  onSend: () => void;
}) {
  return (
    <div className="px-3 pb-3">
      <div className="flex items-end gap-2 rounded-2xl border border-[var(--border)] bg-[var(--field-bg)] py-2 pl-3.5 pr-2 hover:border-[var(--border-hover)] focus-within:border-[var(--border-hover)]">
        <textarea
          ref={boxRef}
          rows={1}
          value={draft}
          aria-label={chat("sideQuestion")}
          className="field-sizing-content max-h-40 min-h-8 min-w-0 flex-1 resize-none self-center bg-transparent py-1 chat-text outline-none"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing)
              return;
            e.preventDefault();
            onSend();
          }}
        />
        <button
          type="button"
          title={chat("send")}
          disabled={!canSend}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)] text-[var(--primary-fg)] hover:bg-[var(--primary-hover)] disabled:opacity-30"
          onClick={onSend}
        >
          <ArrowUpIcon className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
