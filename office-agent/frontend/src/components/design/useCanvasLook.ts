import { useState } from "react";
import type { SaveCanvas } from "../../lib/designCanvas";

export type Scheme = "light" | "dark";

/** How the artboards look on the canvas: light or dark (the server answers each page's
 * `prefers-color-scheme` as asked), and the canvas's variables. A set variable reloads every
 * artboard, since the server puts the variables into each page as it serves it. */
export function useCanvasLook(save: SaveCanvas) {
  const [scheme, setScheme] = useState<Scheme>("light");
  const [variablesOpen, setVariablesOpen] = useState(false);
  const [served, setServed] = useState(0);

  const setVariable = (name: string, value: string) => {
    save({}, undefined, { [name]: value }, () => setServed((n) => n + 1));
  };

  return {
    scheme,
    setScheme,
    variablesOpen,
    setVariablesOpen,
    served,
    setVariable,
    /** Serves every artboard anew, after a page was written from the panel. */
    reload: () => setServed((n) => n + 1),
  };
}
