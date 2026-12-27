import { useEffect, useRef, useState } from "react";
import { getEnvironments } from "../../lib/rest";
import { folderName } from "../../lib/folderName";

type Link = { file?: string; revision?: string };

/** A reference opens a fresh read of its file, never a different workspace's pending link. */
export function useNotesLink(scope: string) {
  const [requested, setRequested] = useState<{ scope: string; link: Link | null; key: number } | null>(null);
  const sequence = useRef(0);
  const dialog = requested?.scope === scope ? requested.link : null;
  const setDialog = (link: Link | null) => {
    const key = link ? ++sequence.current : sequence.current;
    setRequested({ scope, link, key });
  };
  const clearReference = (key: number) => setRequested(value =>
    value?.scope === scope && value.key === key ? { ...value, link: null } : value);
  // A→B→A must not revive a link from the earlier visit.
  useEffect(() => { setRequested(value => value?.scope === scope ? value : null); }, [scope]);
  return { dialog, setDialog, clearReference, key: requested?.scope === scope ? requested.key : 0 };
}

export function useMemoryDock(thread: string, environment: string, folder: string | null | undefined, ready: boolean, shown: boolean, open: () => void) {
  const scope = JSON.stringify([thread, environment, folder]);
  const link = useNotesLink(scope);
  const name = useWorkspaceTitle(environment, folder ?? "", ready && shown);
  const closeRef = useRef<(() => void) | null>(null);
  const openReference = (file: string, revision?: string) => {
    if (!ready || !folder) return;
    link.setDialog({ file, revision });
    open();
  };
  return { ...link, scope, closeRef, name, openReference, canOpen: ready && !!folder, requestClose: () => {
    if (!closeRef.current) return false;
    closeRef.current();
    return true;
  } };
}


function useWorkspaceTitle(environment: string, folder: string, shown: boolean) {
  const [loaded, setLoaded] = useState<{ environment: string; name: string } | null>(null);
  useEffect(() => {
    if (!shown) return;
    let active = true;
    const load = () => void getEnvironments().then(({ environments }) => {
      if (active) setLoaded({ environment, name: environments.find(item => item.id === environment)?.name ?? folderName(folder) });
    }).catch(() => undefined);
    load();
    window.addEventListener("coscribe:allowed-folders-changed", load);
    return () => { active = false; window.removeEventListener("coscribe:allowed-folders-changed", load); };
  }, [environment, folder, shown]);
  return loaded?.environment === environment ? loaded.name : folderName(folder);
}
