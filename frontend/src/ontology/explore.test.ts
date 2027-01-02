import { describe, expect, it } from "vitest";
import type { OntologyNode, OntologyNodeDetail } from "../api/api.types.ts";
import { expand, startWith } from "./explore.ts";

const node = (id: number, type: string): OntologyNode => ({ id, type, label: `${type} ${id}`, props: {} });
const place = node(1, "Destination");
const trip = node(2, "Trip");
const month = node(3, "Season");
const detail: OntologyNodeDetail = {
  node: trip,
  neighbours: [
    { edge: "to", direction: "out", node: place },
    { edge: "in_season", direction: "out", node: month },
  ],
  truncated: false,
  real_trips: null,
};

describe("expand", () => {
  it("expand_adds_neighbours_once", () => {
    const once = expand(startWith([trip]), detail);
    expect([...once.nodes.keys()]).toEqual([2, 1, 3]);
    expect(once.edges).toHaveLength(2);
    expect(expand(once, detail)).toEqual(once);
  });

  it("incoming_edges_point_at_the_node", () => {
    const fromPlace = { ...detail, node: place, neighbours: [{ edge: "to", direction: "in" as const, node: trip }] };
    const explored = expand(startWith([place]), fromPlace);
    expect(explored.edges).toEqual([{ type: "to", source: 2, target: 1 }]);
    // The same edge seen from its other end is not a second one
    expect(expand(explored, detail).edges).toHaveLength(2);
  });
});
