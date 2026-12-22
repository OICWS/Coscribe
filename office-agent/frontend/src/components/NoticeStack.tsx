import { copy } from "../lib/artifactCopy";
import { formatNumber } from "../lib/i18n";
import { useState, type ReactNode } from "react";
import { CloseIcon } from "./icons";

interface NoticeAction {
  label: string;
  /** Shown instead of the label, which then names the button for screen readers and on hover. */
  icon?: ReactNode;
  onClick: () => void;
  title?: string;
  disabled?: boolean;
}

/** One thing waiting on the person, kept above the message box until they act on it or close it. */
export interface Notice {
  id: string;
  icon: ReactNode;
  /** Pictures shown in place of the icon, overlapping when there are several. */
  thumbnails?: string[];
  title: string;
  /** A name the person gave or will read as one (a document's title): the body font, in the text
   * colour. Otherwise the title is set in mono, like a branch or a file name. */
  plainTitle?: boolean;
  /** A few words after the title. */
  detail?: string;
  /** The detail in the body font, as words rather than code. */
  plainDetail?: boolean;
  /** Where it stands, at the right: "Tested", "Testing 2/5". */
  state?: string;
  /** Ready to act on (a draft whose test passed): the row turns lavender. */
  ready?: boolean;
  /** Clicking anywhere on the row outside its buttons, e.g. to scroll to what the notice is about. */
  onOpen?: () => void;
  openTitle?: string;
  actions: NoticeAction[];
  onDismiss?: () => void;
  dismissTitle?: string;
}

function Thumbnails({ sources }: { sources: string[] }) {
  return (
    <span className="flex shrink-0" aria-hidden="true">
      {sources.slice(0, 3).map((src, i) => (
        <img
          key={src}
          src={src}
          alt=""
          loading="lazy"
          className={`h-6 w-9 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] object-cover ${
            i > 0 ? "-ml-3.5 shadow-[0_0_0_2px_var(--notice-bg)]" : ""
          }`}
        />
      ))}
    </span>
  );
}

function NoticeRow({ notice }: { notice: Notice }) {
  const fg = notice.ready ? "text-[var(--notice-ready-fg)]" : "text-[var(--notice-fg)]";
  const text = (
    <>
      <span className={`min-w-0 truncate ${notice.plainTitle ? "font-sans text-[var(--fg)]" : ""}`} title={notice.title}>
        {notice.title}
      </span>
      {notice.detail && (
        <span className={`min-w-0 shrink-[3] truncate max-sm:hidden ${notice.plainTitle || notice.plainDetail ? "font-sans" : ""}`} title={notice.detail}>
          {notice.detail}
        </span>
      )}
    </>
  );
  const opens = Boolean(notice.onOpen);
  const bg = notice.ready
    ? `bg-[var(--notice-ready-bg)] ${opens ? "hover:bg-[var(--notice-ready-hover-bg)]" : ""}`
    : `bg-[var(--notice-bg)] ${opens ? "hover:bg-[var(--notice-hover-bg)]" : ""}`;
  return (
    <div
      className={`group/notice relative flex min-h-[52px] min-w-0 items-center gap-3 rounded-xl px-4 font-mono text-[14px] transition-colors ${fg} ${bg} ${
        opens ? "cursor-pointer has-[button:focus-visible]:ring-2 has-[button:focus-visible]:ring-[var(--border-hover)]" : ""
      }`}
      data-testid="notice"
    >
      {notice.thumbnails?.length ? (
        <Thumbnails sources={notice.thumbnails} />
      ) : (
        <span className={`flex h-4 w-4 shrink-0 items-center justify-center ${notice.ready ? "" : "text-[var(--notice-icon)]"}`}>
          {notice.icon}
        </span>
      )}
      {notice.onOpen ? (
        <button
          type="button"
          className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left outline-none after:absolute after:inset-0 after:rounded-xl after:content-['']"
          title={notice.openTitle}
          onClick={notice.onOpen}
        >
          {text}
        </button>
      ) : (
        <div className="flex min-w-0 flex-1 items-center gap-3">{text}</div>
      )}
      {notice.state && <span className="shrink-0 whitespace-nowrap font-sans text-[14px]">{notice.state}</span>}
      {notice.actions.map((action) => (
        <button
          key={action.label}
          type="button"
          className={`relative z-10 flex h-8 shrink-0 cursor-pointer items-center justify-center whitespace-nowrap rounded-lg bg-[var(--notice-pill-bg)] font-sans text-[14px] text-[var(--notice-pill-fg)] hover:brightness-95 ${
            opens ? "group-hover/notice:bg-[var(--notice-pill-hover-bg)]" : ""
          } disabled:cursor-default disabled:opacity-50 ${
            action.icon ? "w-8" : "px-2.5"
          }`}
          title={action.title ?? (action.icon ? action.label : undefined)}
          aria-label={action.icon ? action.label : undefined}
          disabled={action.disabled}
          onClick={action.onClick}
        >
          {action.icon ?? action.label}
        </button>
      ))}
      {notice.onDismiss && (
        <button
          type="button"
          aria-label={copy("close")}
          title={notice.dismissTitle ?? copy("close")}
          className="relative z-10 -mr-1 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg hover:bg-[color-mix(in_srgb,currentColor_10%,transparent)]"
          onClick={notice.onDismiss}
        >
          <CloseIcon className="h-[18px] w-[18px]" />
        </button>
      )}
    </div>
  );
}

const COLLAPSED = 2;

/** The notices waiting on the person, newest first: two show, and the rest open on "Show N more". */
export function NoticeStack({ notices }: { notices: Notice[] }) {
  const [open, setOpen] = useState(false);
  if (notices.length === 0) return null;
  const newestFirst = [...notices].reverse();
  const shown = open ? newestFirst : newestFirst.slice(0, COLLAPSED);
  const more = notices.length - COLLAPSED;
  return (
    <div className="mx-auto w-full max-w-[880px] px-4 pb-2">
      <div role="region" aria-label={copy("notices")} className="flex flex-col gap-1.5" data-testid="notice-stack">
        <div className={`flex flex-col gap-1.5 ${open ? "max-h-[40vh] overflow-y-auto" : ""}`}>
          {shown.map((notice) => (
            <NoticeRow key={notice.id} notice={notice} />
          ))}
        </div>
        {more > 0 && (
          <button
            type="button"
            className="self-start px-2 text-[14px] text-[var(--fg)] hover:underline"
            onClick={() => setOpen((o) => !o)}
          >
            {open ? copy("less") : copy("more", { amount: formatNumber(more) })}
          </button>
        )}
      </div>
    </div>
  );
}
