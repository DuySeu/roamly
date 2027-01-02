import type { OntologyNode, OntologyNodeDetail } from "../api/api.types.ts";

export interface ExploredEdge {
  type: string;
  source: number;
  target: number;
}

// The part of the stored graph the visitor has opened so far
export interface Explored {
  nodes: ReadonlyMap<number, OntologyNode>;
  edges: readonly ExploredEdge[];
}

// Only these nodes, with no links yet
export function startWith(nodes: OntologyNode[]): Explored {
  return { nodes: new Map(nodes.map((node) => [node.id, node])), edges: [] };
}

// Add a node's neighbours and the edges to them; what is already there is not added again
export function expand(explored: Explored, detail: OntologyNodeDetail): Explored {
  const nodes = new Map(explored.nodes);
  const edges = new Map(explored.edges.map((edge) => [edgeKey(edge), edge]));
  for (const { edge: type, direction, node } of detail.neighbours) {
    if (!nodes.has(node.id)) nodes.set(node.id, node);
    const edge = direction === "out" ? { type, source: detail.node.id, target: node.id } : { type, source: node.id, target: detail.node.id };
    edges.set(edgeKey(edge), edge);
  }
  return { nodes, edges: [...edges.values()] };
}

function edgeKey(edge: ExploredEdge): string {
  return `${edge.source}-${edge.type}-${edge.target}`;
}
