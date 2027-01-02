import { describe, expect, it } from "vitest";
import { type GraphItem, layoutGraph, NODE_HEIGHT, NODE_WIDTH } from "./layout.ts";

const items: GraphItem[] = Array.from({ length: 9 }, (_, i) => ({ id: `n${i}`, label: `Node ${i}`, detail: "", group: "trip" }));
// Every item but the last two hangs from the first
const links = items.slice(1, 7).map((item) => ({ source: "n0", target: item.id, label: "to" }));

describe("layoutGraph", () => {
  it("places_every_item_without_overlap", () => {
    const places = [...layoutGraph(items, links).values()];
    expect(places).toHaveLength(9);
    for (const [i, a] of places.entries()) {
      for (const b of places.slice(i + 1)) {
        expect(Math.abs(a.x - b.x) >= NODE_WIDTH || Math.abs(a.y - b.y) >= NODE_HEIGHT).toBe(true);
      }
    }
  });

  it("puts_items_without_links_in_rows_not_one_column", () => {
    const places = [...layoutGraph(items, []).values()];
    expect(new Set(places.map((p) => p.x)).size).toBeGreaterThan(1);
    expect(new Set(places.map((p) => p.y)).size).toBeGreaterThan(1);
  });

  it("ignores_links_to_missing_items", () => {
    const places = layoutGraph(items.slice(0, 1), [{ source: "n0", target: "gone", label: "to" }]);
    expect([...places.keys()]).toEqual(["n0"]);
  });
});
