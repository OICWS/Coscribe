import { useRef, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { escapeCurrencyDollars } from "../../../lib/currencyDollars";
import { withoutFrontmatter } from "./helpers";
import { CopyButton } from "../../CopyButton";
import { chat } from "../../../lib/chatCopy";

function CopyBlock({ children, table = false }: { children: ReactNode; table?: boolean }) {
  const block = useRef<HTMLDivElement>(null);
  function getText() {
    if (!block.current) return "";
    if (!table) return block.current.querySelector("pre")?.textContent ?? "";
    return [...block.current.querySelectorAll("tr")].map((row) =>
      [...row.cells].map((cell) => cell.textContent?.trim()).join("\t")).join("\n");
  }
  return <div ref={block} className="group/block relative">
    <div className="overflow-x-auto">{table ? <table>{children}</table> : <pre>{children}</pre>}</div>
    <CopyButton getText={getText} title={chat(table ? "tableCopy" : "codeCopy")}
      className="absolute right-1 top-1 rounded-md bg-[var(--bg)] p-1.5 opacity-0 hover:bg-[var(--card-bg)] focus-visible:opacity-100 group-hover/block:opacity-100" />
  </div>;
}

// A package README can contain tracking images. A preview must not fetch them
// or turn paths supplied by the publisher into links to the user's workspace.
export default function PluginMarkdown({ text }: { text: string }) {
  return (
    <div className="prose prose-sm md-prose max-w-none text-[15px] prose-h1:mb-3 prose-h1:text-xl prose-h2:my-4 prose-h2:text-lg @xl:prose-h1:text-2xl @xl:prose-h2:text-xl">
      <ReactMarkdown skipHtml remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]} components={{
        pre: ({ children }) => <CopyBlock>{children}</CopyBlock>,
        table: ({ children }) => <CopyBlock table>{children}</CopyBlock>,
        img: ({ alt }) => <>{alt}</>,
        a: ({ href, children }) => href && /^https?:\/\//i.test(href)
          ? <a href={href} rel="noopener noreferrer" target="_blank">{children}</a>
          : <>{children}</>,
      }}>{escapeCurrencyDollars(withoutFrontmatter(text))}</ReactMarkdown>
    </div>
  );
}
