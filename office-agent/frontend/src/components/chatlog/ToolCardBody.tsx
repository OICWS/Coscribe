import { useContext, useState } from "react";
import { attachmentKind } from "../../lib/attachments";
import { chat } from "../../lib/chatCopy";
import { baseName } from "../../lib/fileMentions";
import { AttachmentDialog } from "../Attachments";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import type { CardBlock, CardList, CardRow } from "./toolCard";

const PICTURES_SHOWN = 12;
const TONE = { muted: "text-[var(--muted)]", struck: "text-[var(--muted)] line-through", plain: "" };

/** An opened tool card: its pictures, its words or its list. */
export function ToolCardBody({ block }: { block: CardBlock }) {
  if (block.kind === "picture") return <Pictures pictures={block.pictures} />;
  if (block.kind === "list") return <List list={block} />;
  return (
    <div
      className={`max-h-60 overflow-y-auto whitespace-pre-wrap px-3 py-2 [overflow-wrap:anywhere] ${
        block.printed ? "font-mono text-xs leading-relaxed" : "text-sm"
      }`}
    >
      {block.text}
    </div>
  );
}

function Pictures({ pictures }: { pictures: { src: string; name: string }[] }) {
  const threadId = useContext(ThreadIdContext);
  const [all, setAll] = useState(false);
  const [shown, setShown] = useState<{ src: string; name: string } | null>(null);
  const single = pictures.length === 1;
  return (
    <div className="px-3 py-2 text-sm">
      {shown && <AttachmentDialog view={{ kind: "image", ...shown }} threadId={threadId} onClose={() => setShown(null)} />}
      <div className={single ? "" : "grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-2"}>
        {(all ? pictures : pictures.slice(0, PICTURES_SHOWN)).map((picture) => (
          <Picture key={picture.src} {...picture} single={single} onOpen={() => setShown(picture)} />
        ))}
      </div>
      {!all && pictures.length > PICTURES_SHOWN && (
        <button type="button" className="mt-2 text-[var(--accent-ink)] hover:underline" onClick={() => setAll(true)}>
          {chat("showAllPictures", { count: pictures.length })}
        </button>
      )}
    </div>
  );
}

/** One picture. It can be gone by the time an old conversation is opened, so it says so. */
function Picture({ src, name, single, onOpen }: { src: string; name: string; single: boolean; onOpen: () => void }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="text-[var(--muted)]">{chat("pictureUnavailable")}</p>;
  return (
    <button type="button" className="block max-w-full" onClick={onOpen}>
      <img
        src={src}
        alt={name}
        loading="lazy"
        className={`rounded-md border border-[var(--border)] ${single ? "max-h-80 max-w-full" : "w-full"}`}
        onError={() => setFailed(true)}
      />
    </button>
  );
}

function List({ list }: { list: CardList }) {
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const [pdf, setPdf] = useState<{ kind: "pdf"; path: string; name: string; page: number } | null>(null);
  const open = (path: string, place?: { page?: number }) => {
    if (place?.page !== undefined && attachmentKind(path) === "pdf") setPdf({ kind: "pdf", path, name: baseName(path), page: place.page });
    else if (view) openMentioned((file) => view(file, place), threadId, path);
  };
  return (
    <div className="flex max-h-80 flex-col gap-1.5 overflow-y-auto px-3 py-2 text-sm [overflow-wrap:anywhere]">
      {pdf && <AttachmentDialog view={pdf} threadId={threadId} initialPage={pdf.page} onClose={() => setPdf(null)} />}
      {list.before.map((line, index) => <p key={index} className={TONE[line.tone ?? "plain"]}>{line.text}</p>)}
      <Rows rows={list.rows} onOpen={view ? open : null} />
      {list.after.map((line) => <p key={line} className="text-[var(--muted)]">{line}</p>)}
    </div>
  );
}

function Rows({ rows, onOpen }: { rows: CardRow[]; onOpen: ((path: string, place?: { page?: number }) => void) | null }) {
  return (
    <ul className="flex flex-col gap-1.5">
      {rows.map((row, index) => (
        <li key={index} className="flex gap-2">
          {row.dot && (
            <span
              role="img"
              aria-label={chat(row.dot)}
              className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${row.dot === "error" ? "bg-[var(--danger)]" : "bg-[var(--warning)]"}`}
            />
          )}
          <div className="min-w-0 flex-1">
            <RowName row={row} onOpen={onOpen} />
            {row.text}
            {row.note && <span className="text-[var(--muted)]">{row.text ? ` ${row.note}` : row.note}</span>}
            {row.lines?.map((line, at) => (
              <p key={at} className={`whitespace-pre-wrap ${TONE[line.tone ?? "plain"]}`}>{line.text}</p>
            ))}
            {row.rows && row.rows.length > 0 && <div className="mt-0.5 pl-3"><Rows rows={row.rows} onOpen={onOpen} /></div>}
          </div>
        </li>
      ))}
    </ul>
  );
}

function RowName({ row, onOpen }: { row: CardRow; onOpen: ((path: string, place?: { page?: number }) => void) | null }) {
  const link = "mr-1.5 text-left font-medium text-[var(--accent-ink)] hover:underline";
  const { open } = row;
  if (open && "url" in open) {
    return <a className={link} href={open.url} target="_blank" rel="noopener noreferrer">{row.name}</a>;
  }
  if (!open || !onOpen) return <span className="mr-1.5 font-medium">{row.name}</span>;
  return (
    <button type="button" className={link} title={open.place ? undefined : open.path} onClick={() => onOpen(open.path, open.place)}>
      {row.name}
    </button>
  );
}
