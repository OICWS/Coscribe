import { type ReactNode, useLayoutEffect, useRef } from "react";
import { sk } from "../../../lib/skillsCopy";
import { ArrowLeftIcon } from "../../icons";
import { hasConnector } from "./helpers";

export function PluginHeader({ name, source, icon, children, onBack, backLabel }: {
  name: string;
  source: string;
  icon: ReactNode;
  children?: ReactNode;
  onBack: () => void;
  backLabel?: string;
}) {
  const back = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    back.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  return (
    <>
      <button ref={back} type="button" className="flex w-fit max-w-full items-center gap-2 text-left text-sm [overflow-wrap:anywhere] hover:opacity-70" onClick={onBack}>
        <ArrowLeftIcon className="h-4 w-4 shrink-0" /> {backLabel ?? sk("yourSkills")}
      </button>
      <header className="flex flex-wrap items-center gap-3">
        {icon}
        <div className="min-w-0 flex-1 basis-32 [overflow-wrap:anywhere]">
          <h2 className="text-lg font-semibold @sm:text-2xl">{name}</h2>
          <p className="text-sm text-[var(--muted)]">{source}</p>
        </div>
        {children && <div className="ml-auto flex flex-wrap items-center gap-2">{children}</div>}
      </header>
    </>
  );
}

function requirementLabel(name: string) {
  switch (name) {
    case "hooks": return sk("group_hook");
    case "agents": return sk("group_agent");
    case "commands": return sk("group_command");
    case "connectors": return sk("group_connector");
    case "app": return sk("app");
    default: return name.toUpperCase();
  }
}

export function Requirements({ items }: { items?: string[] }) {
  if (!items?.length) return null;
  return (
    <div className="rounded-lg bg-[var(--card-bg)] p-3 text-sm leading-relaxed">
      <p className="font-medium">{sk("requires", { name: items.map(requirementLabel).join(", ") })}</p>
      {hasConnector({ requirements: items }) && <p className="text-[var(--muted)]">{sk("declaration")}</p>}
    </div>
  );
}
