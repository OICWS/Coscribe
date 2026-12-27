import { useCallback, useEffect, useState } from "react";
import { getPlaceSize, getStorage, type PlaceId, type PlaceSize, type StoragePlace } from "../../../lib/storagePlaces";

export type Sizes = Partial<Record<PlaceId, PlaceSize | "failed">>;

/** The places, then their sizes one after another: a large folder takes a while to add up, and
 * reading several at once would slow the work under way. */
export function useStorage() {
  const [places, setPlaces] = useState<StoragePlace[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [sizes, setSizes] = useState<Sizes>({});
  const [adding, setAdding] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const run = async () => {
      const found = await getStorage(signal);
      if (signal.aborted) return;
      setPlaces(found);
      // A place that is gone must not stay in the total.
      const listed = new Set<string>(found.map((place) => place.id));
      setSizes((old) => Object.fromEntries(Object.entries(old).filter(([id]) => listed.has(id))));
      for (const { id, exists } of found) {
        const size = exists ? await getPlaceSize(id, signal).catch(() => "failed" as const) : EMPTY;
        if (signal.aborted) return;
        setSizes((old) => ({ ...old, [id]: size }));
      }
      setAdding(false);
    };
    run().catch(() => !signal.aborted && (setFailed(true), setAdding(false)));
    return () => controller.abort();
  }, [attempt]);

  const measure = useCallback(async (id: PlaceId) => {
    const size = await getPlaceSize(id).catch(() => "failed" as const);
    setSizes((old) => ({ ...old, [id]: size }));
  }, []);
  const refresh = useCallback(() => {
    setAdding(true);
    setFailed(false);
    setAttempt((n) => n + 1);
  }, []);
  return { places, failed, sizes, adding, refresh, measure };
}

const EMPTY: PlaceSize = { size: 0, files: 0, unreadable: false, linked: false };
