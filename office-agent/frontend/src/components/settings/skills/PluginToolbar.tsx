import { sk } from "../../../lib/skillsCopy";
import { ArrowLeftIcon, SearchIcon } from "../../icons";
import { SegmentedControl } from "../SegmentedControl";
import { AddMenu } from "./AddMenu";
import { PluginFilterMenu } from "./PluginFilterMenu";
import type { PluginFilter } from "./helpers";
import type { PluginPages } from "./usePluginPages";

export function PluginToolbar({ navigation, onUpload, onSource, onManage, onCustom, onCreate }: {
  navigation: PluginPages;
  onUpload: () => void;
  onSource: () => void;
  onManage: () => void;
  onCustom: () => void;
  onCreate: () => void;
}) {
  const { page, filter, search, scope, sorted, change, previous } = navigation;
  const market = page !== "settings";
  const placeholder = sk(market ? "marketSearch" : "search");
  return (
    <div data-plugin-toolbar="" className="sticky top-0 z-[5] -mx-3 bg-[var(--panel-bg)] px-3 pb-4 @max-sm:pb-3
      before:pointer-events-none before:absolute before:inset-x-0 before:bottom-full before:h-12 before:bg-[var(--panel-bg)]">
      {market && <header className="mb-6 flex flex-col items-start gap-3 @max-sm:mb-4">
        {page !== "market" && (
          <button type="button" className="flex items-center gap-1.5 text-sm hover:underline" onClick={previous}>
            <ArrowLeftIcon className="h-4 w-4" /> {sk("title")}
          </button>
        )}
        <div className="flex items-center gap-2">
          {page === "market" && (
            <button type="button" aria-label={sk("yourSkills")} title={sk("yourSkills")} onClick={previous}
              className="-ml-1 rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]">
              <ArrowLeftIcon className="h-5 w-5" />
            </button>
          )}
          <h2 className="font-serif text-[32px] font-medium leading-tight tracking-tight @max-sm:text-2xl">
            {page === "market" ? sk("title") : navigation.returnLabel}
          </h2>
        </div>
      </header>}
      <div className="flex flex-wrap items-center gap-2.5 @max-sm:gap-1.5">
        <div className="group flex h-9 min-w-0 flex-1 basis-48 items-center gap-2.5 rounded-[10px] bg-[var(--card-bg)] pl-3 pr-1 focus-within:ring-1 focus-within:ring-[var(--focus)] @max-sm:basis-full @max-[13rem]:basis-24">
          <SearchIcon className="h-[18px] w-[18px] shrink-0 text-[var(--muted)] @max-[13rem]:hidden" />
          <input type="search" aria-label={placeholder} placeholder={placeholder} value={search}
            onChange={(e) => change({ search: e.target.value })}
            className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-[var(--muted)] @max-sm:text-sm" />
          <button type="button" title={sk("sort")} aria-label={sk("sort")} aria-pressed={sorted} onClick={() => change({ sorted: !sorted })}
            className="rounded-md p-1.5 text-[var(--muted)] opacity-0 hover:bg-[var(--bg)] group-focus-within:opacity-100 group-hover:opacity-100 aria-pressed:text-[var(--accent)] aria-pressed:opacity-100 [@media(hover:none)]:opacity-100">
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
              <path d="M6 3v18m-4-4 4 4 4-4M13 10l3-7h1l3 7m-6-2h5m-6 6h7l-7 7h7" />
            </svg>
          </button>
        </div>
        <div className="flex max-w-full items-center gap-2 @max-sm:gap-1 @max-sm:[&>div:first-child>button]:px-1.5
          @min-2xl:[&>div:first-child>button]:px-3.5 @min-2xl:[&>div:first-child>button]:text-base @min-2xl:[&>div:first-child>button]:leading-[22px]
          @max-[21rem]:[&>div:first-child>button]:px-1.5 @max-[21rem]:[&>div:first-child>button]:text-[13px]
          @max-[13rem]:contents @max-[13rem]:[&>div:first-child]:order-last @max-[13rem]:[&>div:first-child]:w-full
          @max-[13rem]:[&>div:first-child]:justify-between @max-[13rem]:[&>div:first-child>button]:px-1 @max-[13rem]:[&>div:first-child>button]:text-xs">
          <SegmentedControl<PluginFilter> value={filter} onChange={(value) => change({ filter: value })} options={[
            { value: "all", label: sk("all") }, { value: "connectors", label: sk("connectors") }, { value: "skills", label: sk("skills") },
          ]} />
          <PluginFilterMenu page={page} value={scope} onChange={(value) => change({ scope: value })} />
        </div>
        {market && <div className="ml-auto" data-plugin-key="add">
          <AddMenu onUpload={onUpload} onCreate={onCreate} onSource={onSource} onManage={onManage} onCustom={onCustom} />
        </div>}
      </div>
    </div>
  );
}
