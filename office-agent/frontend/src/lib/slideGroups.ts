import type { Box } from "./slideSource";

type Change = { action: "delete" } | { action: "tint"; color: string } | { action: "move"; x: number; y: number };

interface Node {
  key: string;
  parent: string | null;
  kind: string;
  members: number[];
  local_box: Box | null;
  world_box: Box | null;
  transform: [number, number, number, number, number, number];
  actions: Change["action"][];
  refusal: string | null;
}

interface Tree {
  revision: string;
  width: number;
  height: number;
  tree: Node[];
}

/** One inspected revision. Members identify rendered layers, never write targets.
 * Pointer coordinates and drag distances are in unzoomed editor canvas pixels. */
export function slideGroups<T>(
  selection: Tree,
  canvas: { width: number; height: number },
  save: (revision: string, key: string, change: Change) => Promise<T>,
) {
  const { revision, width, height, tree } = selection;
  const sx = canvas.width / width, sy = canvas.height / height;
  const nodes = new Map(tree.map(node => [node.key, node]));
  const groups = new Set<string>();
  const drawings = new Set<number>();
  for (const node of tree) {
    if (node.kind !== "icon" || !node.parent) continue;
    for (const member of node.members) drawings.add(member);
    let key: string | null = node.parent;
    while (key && !groups.has(key)) {
      groups.add(key);
      key = nodes.get(key)?.parent ?? null;
    }
  }
  if (!groups.size) return null;
  const layers = tree.filter(node => groups.has(node.key) || (node.kind === "icon" && node.parent));
  const members = new Set(layers);
  const owns = (node: Node) => members.has(node);
  function box(node: Node): Box | null {
    if (!owns(node) || !node.world_box) return null;
    const [x, y, w, h] = node.world_box;
    return [x * sx, y * sy, w * sx, h * sy];
  }
  function children(parent: Node | null) {
    if (parent && !owns(parent)) return [];
    return layers.filter(node => node.parent === (parent?.key ?? null));
  }
  function parent(node: Node) {
    return owns(node) && node.parent ? nodes.get(node.parent) ?? null : null;
  }
  function navigate(node: Node, key: "Enter" | "Escape" | "ArrowUp" | "ArrowDown") {
    if (!owns(node)) return null;
    if (key === "Escape") return parent(node);
    if (key === "Enter") return children(node).at(-1) ?? node;
    const siblings = children(parent(node));
    const step = key === "ArrowUp" ? 1 : -1;
    return siblings[(siblings.indexOf(node) + step + siblings.length) % siblings.length];
  }
  function hit(member: number, x: number, y: number, within: Node | null = null): Node | null {
    if (!drawings.has(member)) return null; // Leave separately rendered text to the text editor.
    // The engine emits siblings in paint order. A keyboard user can still
    // reach the covered sibling via children(), even at identical bounds.
    return children(within).findLast(node => {
      const bounds = box(node);
      if (!bounds || !node.members.includes(member)) return false;
      const [l, t, w, h] = bounds;
      if (!(l <= x && x < l + w && t <= y && y < t + h)) return false;
      // A residual drawing also contains its background. Only the icon/ancestor
      // hit selects the inspected tree; other drawing hits remain ordinary edits.
      return node.kind === "icon" || hit(member, x, y, node) !== null;
    }) ?? null;
  }
  function pointerDown(
    event: Pick<PointerEvent, "clientX" | "clientY" | "preventDefault">,
    origin: Pick<DOMRect, "left" | "top">, zoom: number, member: number, within: Node | null = null,
  ) {
    const target = hit(member, (event.clientX - origin.left) / zoom, (event.clientY - origin.top) / zoom, within);
    // Keep browser focus on the new selection. A miss belongs to the editor.
    if (target) event.preventDefault();
    return target;
  }
  async function edit(node: Node, change: Exclude<Change, { action: "move" }> | { action: "move"; dx: number; dy: number }) {
    if (!owns(node) || node.kind !== "icon" || node.refusal || !node.actions.includes(change.action)) {
      throw new Error("This icon cannot be edited in this slide revision.");
    }
    if (change.action !== "move") return save(revision, node.key, change);
    // A delta cancels translations. Ancestor scale (including mirroring)
    // must be undone before adding it to the authored local coordinates.
    let dx = change.dx / sx, dy = change.dy / sy;
    for (let group = parent(node); group; group = parent(group)) {
      const [a, b, c, d] = group.transform;
      if (b || c || !a || !d) throw new Error("Unsupported icon transform.");
      dx /= a;
      dy /= d;
    }
    if (!node.local_box || !Number.isFinite(dx) || !Number.isFinite(dy)) throw new Error("Invalid icon position.");
    return save(revision, node.key, { action: "move", x: node.local_box[0] + dx, y: node.local_box[1] + dy });
  }
  return { revision, box, hit, pointerDown, parent, children, navigate, edit };
}
