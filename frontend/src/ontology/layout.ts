import { Graph, layout } from "@dagrejs/dagre";
import type { OntologyGroup } from "../api/api.types.ts";

export const NODE_WIDTH = 144;
export const NODE_HEIGHT = 48;
// Between two columns there must be room for the name of an edge
const COLUMN_GAP = 88;
const ROW_GAP = 16;
// How many items without links share a row
const GRID_COLUMNS = 4;

export interface GraphItem {
  id: string;
  label: string;
  detail: string;
  group: OntologyGroup;
}

export interface GraphLink {
  source: string;
  target: string;
  label: string;
}

// The top left corner of every item: linked ones from left to right along their links, the others in
// a grid below them
export function layoutGraph(items: GraphItem[], links: GraphLink[]): Map<string, { x: number; y: number }> {
  const ids = new Set(items.map((item) => item.id));
  const known = links.filter((link) => ids.has(link.source) && ids.has(link.target));
  const linked = new Set(known.flatMap((link) => [link.source, link.target]));
  const places = new Map<string, { x: number; y: number }>();

  // Dagre gives centres
  const graph = new Graph();
  graph.setGraph({ rankdir: "LR", nodesep: ROW_GAP, ranksep: COLUMN_GAP });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const id of linked) graph.setNode(id, { width: NODE_WIDTH, height: NODE_HEIGHT });
  for (const link of known) graph.setEdge(link.source, link.target);
  if (linked.size > 0) layout(graph);
  for (const id of linked) {
    const { x = 0, y = 0 } = graph.node(id) as { x?: number; y?: number };
    places.set(id, { x: x - NODE_WIDTH / 2, y: y - NODE_HEIGHT / 2 });
  }

  const bottom = Math.max(0, ...[...places.values()].map((place) => place.y + NODE_HEIGHT + 2 * ROW_GAP));
  for (const [i, item] of items.filter((entry) => !linked.has(entry.id)).entries()) {
    places.set(item.id, {
      x: (i % GRID_COLUMNS) * (NODE_WIDTH + ROW_GAP),
      y: bottom + Math.floor(i / GRID_COLUMNS) * (NODE_HEIGHT + ROW_GAP),
    });
  }
  return places;
}
