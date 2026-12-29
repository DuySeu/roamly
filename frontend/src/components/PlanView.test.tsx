import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Plan, PlanItem, Trip } from "../api/api.types.ts";
import { apiUrl } from "../api/client.ts";
import { ABROAD_TRIP_ID, DOMESTIC_TRIP_ID } from "../mocks/fixtures.ts";
import { mockDb } from "../mocks/mockDb.ts";
import { server } from "../mocks/server.ts";
import { renderApp } from "../test/renderApp.tsx";
import { renderWithProviders } from "../test/renderWithProviders.tsx";
import { type PlanTab, parsePlanTab } from "./planTab.ts";
import { PlanView } from "./PlanView.tsx";

// A seeded trip with its plan
function seeded(id: string): Trip & { plan: Plan } {
  const { job_started_at: _j, ...trip } = mockDb.trips.find((t) => t.id === id) as (typeof mockDb.trips)[number];
  return trip as Trip & { plan: Plan };
}

// Render the plan on one tab
function renderPlan(trip: Trip & { plan: Plan }, tab: PlanTab = "itinerary", onTabChange = vi.fn()) {
  return renderWithProviders(<PlanView trip={trip} tab={tab} onTabChange={onTabChange} />);
}

describe("PlanView", () => {
  it("keeps_the_items_in_the_order_the_server_sent", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    const [first, ...rest] = trip.plan.days as [Plan["days"][number], ...Plan["days"]];
    const [ticket, visit] = first.items as [PlanItem, PlanItem];
    const untimed = { ...visit, id: "it_99", title: "Afternoon coffee", start_time: null, end_time: null };
    const days = [{ ...first, items: [...first.items, untimed] }, ...rest];
    renderPlan({ ...trip, plan: { ...trip.plan, days } });
    const cards = within(screen.getByRole("tabpanel", { name: "Itinerary" })).getAllByRole("heading", { level: 3 });
    expect(cards).toHaveLength(4);
    const titles = within(cards[0]?.closest("li") as HTMLElement).getAllByRole("listitem").map((li) => li.textContent);
    expect(titles.at(-1)).toContain("Afternoon coffee");
    expect(titles[0]).toContain(ticket.title);
  });

  it("shows how to get to an item", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID));
    expect(screen.getByText("10 min walk from the resort")).toBeInTheDocument();
    expect(screen.getByText("Jeep pickup from the hotel, 40 min")).toBeInTheDocument();
  });

  it("typical_weather_day_shows_typical_badge", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID));
    const badges = screen.getAllByText("Typical");
    expect(badges).toHaveLength(1);
    expect(badges[0]).toHaveAttribute("title", "Based on the same dates last year");
  });

  it("over_budget_warning_states_the_amount", () => {
    const trip = seeded(ABROAD_TRIP_ID);
    renderPlan(trip, "overview");
    const over = Number(trip.total_cost_vnd) - 10_000_000;
    const amount = new Intl.NumberFormat("en-US", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(over);
    expect(screen.getByText(`Over budget by ${amount}`)).toBeInTheDocument();
  });

  it("abroad_trip_shows_rate_line", () => {
    renderPlan(seeded(ABROAD_TRIP_ID), "overview");
    expect(screen.getByText("1 THB = 720.5 VND (2026-11-16)")).toBeInTheDocument();
  });

  it("domestic_trip_has_no_rate_line", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), "overview");
    expect(screen.queryByText(/^1 [A-Z]{3} = /)).toBeNull();
  });

  it("transport_shows_only_the_chosen_option_of_each_leg_with_its_times", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), "transport");
    const outbound = screen.getByRole("region", { name: /^Getting there/ });
    expect(within(outbound).getByText("Phương Trang sleeper bus, Sài Gòn to Đà Lạt")).toBeInTheDocument();
    expect(within(outbound).getByText("06:30 → 13:00")).toBeInTheDocument();
    expect(screen.queryByText("Vietjet SGN to DLI")).toBeNull();
    expect(screen.queryByText("Chosen")).toBeNull();
    expect(screen.queryByText("Pros")).toBeNull();
    expect(screen.getByRole("region", { name: /^Getting back/ })).toBeInTheDocument();
    const around = screen.getByRole("region", { name: "Getting around" });
    const about = new Intl.NumberFormat("en-US", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(120000);
    expect(within(around).getByText(`~${about}`)).toBeInTheDocument();
    expect(screen.queryByText("Estimate")).toBeNull();
  });

  it.each(["itinerary", "transport", "checklist"] as const)("%s_marks_estimates_with_a_symbol_not_a_badge", (tab) => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), tab);
    expect(screen.queryByText("Estimate")).toBeNull();
    expect(screen.queryByText("Chosen")).toBeNull();
  });

  it("stay_shows_only_the_chosen_place_with_its_dates", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), "transport");
    const stay = screen.getByRole("region", { name: "Stay" });
    expect(within(stay).getByText("Dalat Wonder Resort")).toBeInTheDocument();
    expect(screen.queryByText("Pine Hill Homestay")).toBeNull();
    expect(within(stay).getByText(/ → /)).toBeInTheDocument();
  });

  it("header_shows_title_totals_and_tab_bar_on_every_tab", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), "checklist");
    expect(screen.getByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ })).toBeInTheDocument();
    expect(screen.getByText("Plan total")).toBeInTheDocument();
    const tabs = within(screen.getByRole("tablist", { name: "Plan sections" })).getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual(["Overview", "Itinerary", "Transport & stay", "Checklist"]);
    expect(screen.getByRole("tab", { name: "Checklist" })).toHaveAttribute("aria-selected", "true");
  });

  it("only_the_active_panel_renders", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    renderPlan(trip, "itinerary");
    expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
    expect(within(screen.getByRole("tabpanel", { name: "Itinerary" })).getAllByRole("heading", { level: 3 })).toHaveLength(4);
    expect(screen.queryByText(trip.plan.summary)).toBeNull();
  });

  it("clicking_a_tab_calls_on_tab_change", async () => {
    const onTabChange = vi.fn();
    renderPlan(seeded(DOMESTIC_TRIP_ID), "itinerary", onTabChange);
    await userEvent.click(screen.getByRole("tab", { name: "Transport & stay" }));
    expect(onTabChange).toHaveBeenCalledWith("transport");
  });

  it("arrow_keys_move_between_tabs_and_wrap", async () => {
    const onTabChange = vi.fn();
    renderPlan(seeded(DOMESTIC_TRIP_ID), "overview", onTabChange);
    screen.getByRole("tab", { name: "Overview" }).focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onTabChange).toHaveBeenLastCalledWith("checklist");
    await userEvent.keyboard("{End}");
    expect(onTabChange).toHaveBeenLastCalledWith("checklist");
    await userEvent.keyboard("{ArrowRight}");
    expect(onTabChange).toHaveBeenLastCalledWith("itinerary");
  });

  it("overview_tab_marks_warnings", () => {
    renderPlan(seeded(ABROAD_TRIP_ID), "itinerary");
    expect(screen.getByRole("tab", { name: "Overview, has warnings" })).toBeInTheDocument();
  });

  it("overview_tab_has_no_mark_without_warnings", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    renderPlan({ ...trip, plan: { ...trip.plan, warnings: [] } }, "itinerary");
    expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
  });

  it("empty_stay_and_checklist_tabs_show_an_empty_line", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    const empty = { ...trip, plan: { ...trip.plan, accommodation: [], checklist: [] } };
    const { unmount } = renderPlan(empty, "transport");
    expect(screen.getByRole("tabpanel", { name: "Transport & stay" })).toHaveTextContent("No place to stay in this plan yet.");
    unmount();
    renderPlan(empty, "checklist");
    expect(screen.getByRole("tabpanel", { name: "Checklist" })).toHaveTextContent("The checklist is empty.");
  });

  it("parse_plan_tab_falls_back_to_itinerary", () => {
    expect(parsePlanTab("transport")).toBe("transport");
    expect(parsePlanTab("bogus")).toBe("itinerary");
    expect(parsePlanTab(null)).toBe("itinerary");
  });

  it("overview_shows_trip_weather_with_typical_badge_and_a_chip_per_day", () => {
    renderPlan(seeded(DOMESTIC_TRIP_ID), "overview");
    const weather = screen.getByRole("region", { name: "Weather" });
    expect(within(weather).getByText(/^\d+-\d+ °C · [\d.]+ mm$/)).toBeInTheDocument();
    expect(within(weather).getByText("Typical")).toBeInTheDocument();
    expect(within(weather).getAllByRole("listitem")).toHaveLength(4);
  });

  it("overview_hides_weather_when_no_day_has_it", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    renderPlan({ ...trip, plan: { ...trip.plan, days: trip.plan.days.map((d) => ({ ...d, weather: null })) } }, "overview");
    expect(screen.queryByRole("region", { name: "Weather" })).toBeNull();
  });

  it("overview_lists_tips", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    renderPlan({ ...trip, plan: { ...trip.plan, tips: ["Bring a jacket", "Book the train early"] } }, "overview");
    const tips = screen.getByRole("region", { name: "Good to know" });
    expect(within(tips).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Bring a jacket", "Book the train early"]);
  });

  it("overview_without_tips_says_so", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    renderPlan({ ...trip, plan: { ...trip.plan, tips: [] } }, "overview");
    expect(screen.getByRole("region", { name: "Good to know" })).toHaveTextContent("No tips for this trip yet.");
  });

  it("overview_shows_travel_styles_and_hides_them_when_none", () => {
    const trip = seeded(DOMESTIC_TRIP_ID);
    const { unmount } = renderPlan({ ...trip, travel_styles: ["food", "nature"] }, "overview");
    const styles = within(screen.getByRole("region", { name: "Travel style" })).getAllByRole("listitem");
    expect(styles.map((li) => li.textContent)).toEqual(["Food", "Nature"]);
    unmount();
    renderPlan({ ...trip, travel_styles: [] }, "overview");
    expect(screen.queryByRole("region", { name: "Travel style" })).toBeNull();
  });

  it("overview_sections_follow_the_spec_order", () => {
    renderPlan(seeded(ABROAD_TRIP_ID), "overview");
    const names = screen.getAllByRole("region").map((region) => region.querySelector("h3")?.textContent);
    expect(names).toEqual(["Weather", "Good to know", "Travel style"]);
  });

  it("export_button_downloads_from_the_export_route_when_plan_exists", async () => {
    const requested: string[] = [];
    server.use(
      http.get(apiUrl("/trips/:tripId/export.xlsx"), ({ request }) => {
        requested.push(new URL(request.url).pathname);
        return new HttpResponse(new Blob(["x"]), {
          headers: { "Content-Disposition": "attachment; filename=\"Da Nang.xlsx\"; filename*=UTF-8''%C4%90%C3%A0%20N%E1%BA%B5ng.xlsx" },
        });
      }),
    );
    URL.createObjectURL = () => "blob:mock";
    URL.revokeObjectURL = () => undefined;
    const names: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}`);
    await user.click(await screen.findByRole("button", { name: "Export to Excel" }));
    await expect.poll(() => requested).toEqual([`/trips/${DOMESTIC_TRIP_ID}/export.xlsx`]);
    await expect.poll(() => names).toEqual(["Đà Nẵng.xlsx"]);
    click.mockRestore();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
