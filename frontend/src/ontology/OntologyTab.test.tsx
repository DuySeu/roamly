import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import type { OntologySchema } from "../api/api.types.ts";
import { apiUrl } from "../api/client.ts";
import { ONTOLOGY_SCHEMA } from "../mocks/fixtures.ts";
import { server } from "../mocks/server.ts";
import { renderApp } from "../test/renderApp.tsx";

const PATH = "/dashboard?tab=ontology";
const LAZY = { timeout: 5000 };

function serveSchema(schema: OntologySchema) {
  server.use(http.get(apiUrl("/ontology"), () => HttpResponse.json({ success: true, data: schema })));
}

// The text list beside the graph
async function shownNodes() {
  return within(await screen.findByRole("group", { name: /nodes shown/i }, LAZY));
}

describe("OntologyTab, schema view", () => {
  it("lists_every_node_type_with_its_count", async () => {
    renderApp(PATH);
    const list = await shownNodes();
    expect(list.getAllByRole("button")).toHaveLength(ONTOLOGY_SCHEMA.nodes.length);
    expect(list.getByRole("button", { name: "Trip 4" })).toBeInTheDocument();
    expect(list.getByRole("button", { name: "Request" })).toBeInTheDocument();
  });

  it("shows_a_type_the_frontend_does_not_know", async () => {
    const hotel: OntologySchema["nodes"][number] = {
      type: "Hotel",
      label: { vi: "Khách sạn", en: "Hotel" },
      group: "shared",
      count: 2,
      props: [{ name: "stars", type: "integer", label: { vi: "Số sao", en: "Stars" } }],
    };
    serveSchema({ ...ONTOLOGY_SCHEMA, nodes: [...ONTOLOGY_SCHEMA.nodes, hotel] });
    const { user } = renderApp(PATH, { lang: "vi" });
    const list = within(await screen.findByRole("group", { name: /node đang hiện/i }, LAZY));
    await user.click(list.getByRole("button", { name: "Khách sạn 2" }));
    expect(within(screen.getByRole("region", { name: "Khách sạn" })).getByText("Số sao")).toBeInTheDocument();
  });

  it("selecting_a_type_shows_its_properties", async () => {
    const { user } = renderApp(PATH);
    const trip = (await shownNodes()).getByRole("button", { name: "Trip 4" });
    await user.click(trip);
    expect(trip).toHaveAttribute("aria-pressed", "true");
    const details = within(screen.getByRole("region", { name: "Trip" }));
    expect(details.getByText("Budget/person")).toBeInTheDocument();
    expect(details.getByText("Money (VND)")).toBeInTheDocument();
    expect(details.getByText("Trip → to → Destination")).toBeInTheDocument();
  });

  it("empty_store_shows_the_import_command", async () => {
    serveSchema({ ...ONTOLOGY_SCHEMA, nodes: ONTOLOGY_SCHEMA.nodes.map((n) => ({ ...n, count: n.count === null ? null : 0 })) });
    renderApp(PATH);
    expect(await screen.findByText("PYTHONPATH=src python scripts/import_trips.py <folder>", {}, LAZY)).toBeInTheDocument();
  });

  it("load_error_offers_a_retry", async () => {
    let isDown = true;
    server.use(
      http.get(apiUrl("/ontology"), () =>
        isDown
          ? HttpResponse.json({ success: false, error: { code: "internal_error", message: "boom" } }, { status: 500 })
          : HttpResponse.json({ success: true, data: ONTOLOGY_SCHEMA }),
      ),
    );
    const { user } = renderApp(PATH);
    const retry = await screen.findByRole("button", { name: "Try again" }, LAZY);
    isDown = false;
    await user.click(retry);
    expect((await shownNodes()).getByRole("button", { name: "Trip 4" })).toBeInTheDocument();
  }, 10_000);

  it("labels_follow_the_language", async () => {
    const { unmount } = renderApp(PATH, { lang: "vi" });
    const list = within(await screen.findByRole("group", { name: /node đang hiện/i }, LAZY));
    expect(list.getByRole("button", { name: /^Điểm đến/ })).toBeInTheDocument();
    unmount();
    renderApp(PATH, { lang: "en" });
    expect((await shownNodes()).getByRole("button", { name: /^Destination/ })).toBeInTheDocument();
  });
});

describe("OntologyTab, data view", () => {
  async function openData(lang: "en" | "vi" = "en") {
    const { user } = renderApp(PATH, { lang });
    await user.click(await screen.findByRole("button", { name: lang === "en" ? "Data" : "Dữ liệu" }, LAZY));
    return user;
  }
  const names = (list: Awaited<ReturnType<typeof shownNodes>>) => list.getAllByRole("button").map((b) => b.textContent);

  it("starts_with_destinations_only", async () => {
    await openData();
    await screen.findByRole("button", { name: /^Quy Nhơn/ });
    expect(names(await shownNodes())).toEqual(["Bangkok Destination", "Đà Lạt Destination", "Quy Nhơn Destination"]);
  });

  it("selecting_a_destination_adds_its_trips", async () => {
    const user = await openData();
    await user.click(await screen.findByRole("button", { name: /^Quy Nhơn/ }));
    expect(await screen.findByRole("button", { name: "Quy Nhơn 12/2025 Trip" })).toBeInTheDocument();
    const details = within(screen.getByRole("region", { name: "Quy Nhơn" }));
    expect(details.getByText("3-4")).toBeInTheDocument();
    expect(details.getByText(/₫3,000,000.*travel not included/)).toBeInTheDocument();
    expect(details.getByText("Quy Nhơn 12/2025 → to → Quy Nhơn")).toBeInTheDocument();
  });

  it("planned_costs_are_marked", async () => {
    const user = await openData("vi");
    await user.click(await screen.findByRole("button", { name: /^Đà Lạt/ }));
    expect(await screen.findByText(/chi phí dự kiến.*chưa gồm tiền đi lại/)).toBeInTheDocument();
  });

  it("values_are_formatted_by_their_type", async () => {
    const user = await openData();
    await user.type(screen.getByRole("textbox", { name: "Search" }), "12/2025");
    await user.click(await screen.findByRole("button", { name: "Quy Nhơn 12/2025 Trip" }));
    const details = within(screen.getByRole("region", { name: "Quy Nhơn 12/2025" }));
    expect(details.getByText("Sat, Dec 20, 2025")).toBeInTheDocument();
    expect(details.getByText("₫3,500,000")).toBeInTheDocument();
    expect(details.getByText("Couple")).toBeInTheDocument();
  });

  it("search_replaces_the_graph_and_clearing_restores_it", async () => {
    const user = await openData();
    const search = screen.getByRole("textbox", { name: "Search" });
    await user.type(search, "ky co");
    expect(await screen.findByRole("button", { name: "Kỳ Co Place" })).toBeInTheDocument();
    expect(names(await shownNodes())).toHaveLength(1);
    await user.clear(search);
    expect(await screen.findByRole("button", { name: /^Bangkok/ })).toBeInTheDocument();
  });

  it("no_match_says_so", async () => {
    const user = await openData();
    await user.type(screen.getByRole("textbox", { name: "Search" }), "zzz");
    expect(await screen.findByText("No node matches “zzz”")).toBeInTheDocument();
  });

  it("truncated_neighbours_are_announced", async () => {
    server.use(
      http.get(apiUrl("/ontology/nodes/:id"), () =>
        HttpResponse.json({ success: true, data: { node: { id: 1, type: "Destination", label: "Quy Nhơn", props: {} }, neighbours: [], truncated: true, real_trips: null } }),
      ),
    );
    const user = await openData();
    await user.click(await screen.findByRole("button", { name: /^Quy Nhơn/ }));
    expect(await screen.findByText("Showing the first 100 neighbours")).toBeInTheDocument();
  });

  it("a_node_gone_after_an_import_resets_the_view", async () => {
    const user = await openData();
    await user.type(screen.getByRole("textbox", { name: "Search" }), "ky co");
    const old = await screen.findByRole("button", { name: "Kỳ Co Place" });
    server.use(
      http.get(apiUrl("/ontology/nodes/:id"), () => HttpResponse.json({ success: false, error: { code: "not_found", message: "gone" } }, { status: 404 })),
    );
    await user.click(old);
    expect(await screen.findByRole("button", { name: /^Bangkok/ })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("The data was imported again");
    expect(screen.getByRole("textbox", { name: "Search" })).toHaveValue("");
    expect(screen.queryByRole("region", { name: "Kỳ Co" })).not.toBeInTheDocument();
  });

  it("a_node_that_fails_to_load_offers_a_retry", async () => {
    server.use(
      http.get(apiUrl("/ontology/nodes/:id"), () => HttpResponse.json({ success: false, error: { code: "rate_limited", message: "slow" } }, { status: 429 })),
    );
    const user = await openData();
    await user.click(await screen.findByRole("button", { name: /^Quy Nhơn/ }));
    server.resetHandlers();
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Quy Nhơn 12/2025 Trip" })).toBeInTheDocument();
  });
});
