import { screen, waitFor } from "@testing-library/react";
import type userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import type { Place } from "../api/api.types.ts";
import { apiUrl } from "../api/client.ts";
import { addDays, todayInVietnam } from "../format/dates.ts";
import { PLACES, SEED_CONVERSATION_ID } from "../mocks/fixtures.ts";
import { mockDb } from "../mocks/mockDb.ts";
import { server } from "../mocks/server.ts";
import { renderApp } from "../test/renderApp.tsx";

const BANGKOK = PLACES.find((p) => p.name === "Bangkok") as Place;

// Type into the destination combobox and pick the option with that name
async function pickPlace(user: ReturnType<typeof userEvent.setup>, typed: string, name: RegExp) {
  await user.type(screen.getByRole("combobox", { name: "Destination" }), typed);
  await user.click(await screen.findByRole("option", { name }, { timeout: 2000 }));
}

// Fill every required field except the destination
async function fillRequired(user: ReturnType<typeof userEvent.setup>) {
  const start = addDays(todayInVietnam(), 7);
  await user.type(screen.getByLabelText("Start date"), start);
  await user.type(screen.getByLabelText("End date"), addDays(start, 3));
  await user.click(screen.getByRole("checkbox", { name: "Nature" }));
  await user.type(screen.getByLabelText("Budget (VND)"), "5000000");
}

describe("NewTripPage", () => {
  it("typing_then_picking_a_place_and_submitting_opens_the_trip_page", async () => {
    const { user } = renderApp("/trips/new");
    await pickPlace(user, "da la", /Đà Lạt/);
    await fillRequired(user);
    expect(screen.getByLabelText("Budget (VND)")).toHaveValue("5,000,000");
    await user.click(screen.getByRole("button", { name: "Plan this trip" }));
    await waitFor(() => expect(mockDb.trips.some((t) => t.destination.name === "Đà Lạt" && t.status === "queued")).toBe(true));
    const created = mockDb.trips.at(-1);
    expect(created).toMatchObject({ budget_amount: "5000000.00", travel_styles: ["nature"], language: "en" });
    expect(created).not.toHaveProperty("group_type");
    expect(created).not.toHaveProperty("transport_modes");
    expect(created).not.toHaveProperty("conversation_id");
  });

  it("ai_budget_radio_hides_the_amount_and_creates_a_trip_without_budget", async () => {
    const { user } = renderApp("/trips/new");
    await pickPlace(user, "da la", /Đà Lạt/);
    await fillRequired(user);
    await user.click(screen.getByRole("radio", { name: "Suggested by AI" }));
    expect(screen.queryByLabelText("Budget (VND)")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Plan this trip" }));
    await waitFor(() => expect(mockDb.trips.at(-1)).toMatchObject({ destination: { name: "Đà Lạt" }, status: "queued" }));
    expect(mockDb.trips.at(-1)).toMatchObject({ budget_amount: null, budget_scope: null });
  });

  it("choosing_an_own_hotel_shows_the_hotel_input", async () => {
    const { user } = renderApp("/trips/new");
    expect(screen.queryByLabelText("Hotel name or address")).toBeNull();
    await user.click(screen.getByRole("radio", { name: "I have a hotel" }));
    expect(screen.getByLabelText("Hotel name or address")).toBeInTheDocument();
    expect(screen.getByLabelText("Price per night (VND)")).toBeInTheDocument();
  });

  it("choosing_own_transport_shows_the_leg_fields", async () => {
    const { user } = renderApp("/trips/new");
    expect(screen.queryByLabelText("Outbound mode")).toBeNull();
    await user.click(screen.getByRole("radio", { name: "I have a plan" }));
    expect(screen.getByLabelText("Outbound mode")).toBeInTheDocument();
    expect(screen.getByLabelText("Outbound departure time")).toBeInTheDocument();
    expect(screen.getByLabelText("Outbound price per person (VND)")).toBeInTheDocument();
    expect(screen.getByText("VND per person, optional")).toBeInTheDocument();
    expect(screen.getByText("Departure time, optional")).toBeInTheDocument();
    expect(screen.queryByLabelText("Return mode")).toBeNull();
    await user.click(screen.getByRole("checkbox", { name: "Same as outbound" }));
    expect(screen.getByLabelText("Return mode")).toBeInTheDocument();
    expect(screen.getByLabelText("Getting around")).toBeInTheDocument();
  });

  it("the_hotel_section_is_gone_when_both_dates_are_equal", async () => {
    const { user } = renderApp("/trips/new");
    expect(screen.getByRole("radio", { name: "I have a hotel" })).toBeInTheDocument();
    const start = addDays(todayInVietnam(), 7);
    await user.type(screen.getByLabelText("Start date"), start);
    await user.type(screen.getByLabelText("End date"), start);
    expect(screen.queryByRole("radio", { name: "I have a hotel" })).toBeNull();
  });

  it("typing_after_picking_clears_the_destination", async () => {
    const { user } = renderApp("/trips/new");
    await pickPlace(user, "da la", /Đà Lạt/);
    await user.type(screen.getByRole("combobox", { name: "Destination" }), "x");
    await fillRequired(user);
    await user.click(screen.getByRole("button", { name: "Plan this trip" }));
    expect(await screen.findByText("Pick the destination from the search.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Destination" })).toHaveFocus();
  });

  it("place_search_sends_ui_language_and_names_the_country_from_its_code", async () => {
    let language: string | null = null;
    server.use(
      http.get(apiUrl("/places"), ({ request }) => {
        language = new URL(request.url).searchParams.get("language");
        return HttpResponse.json({ success: true, data: [BANGKOK], error: null, meta: null });
      }),
    );
    const { user } = renderApp("/trips/new", { lang: "vi" });
    await user.type(screen.getByRole("combobox"), "ba");
    const option = await screen.findByRole("option", { name: /Bangkok/ }, { timeout: 2000 });
    expect(option).toHaveTextContent("Thái Lan");
    expect(language).toBe("vi");
  });

  it("keyboard_picks_a_place_with_arrow_and_enter", async () => {
    const { user } = renderApp("/trips/new");
    const box = screen.getByRole("combobox", { name: "Destination" });
    await user.type(box, "ba");
    await screen.findByRole("option", { name: /Bangkok/ }, { timeout: 2000 });
    await user.keyboard("{ArrowDown}{Enter}");
    expect(box).toHaveValue("Bangkok");
    expect(box).toHaveAttribute("aria-expanded", "false");
  });

  it("hovering_a_travel_style_shows_its_description", async () => {
    const { user } = renderApp("/trips/new");
    const food = await screen.findByRole("checkbox", { name: "Food" });
    expect(food).toHaveAccessibleDescription("Street food, markets, local specialties and well-known restaurants.");
    expect(screen.getByText(/to see what it adds to the plan/)).toBeInTheDocument();
    await user.hover(screen.getByText("Food"));
    expect(screen.queryByText(/to see what it adds to the plan/)).toBeNull();
    expect(screen.getByText("Food:").closest("p")).toHaveTextContent("Food: Street food, markets, local specialties and well-known restaurants.");
    expect(screen.queryByLabelText("Group")).toBeNull();
  });

  it("origin_defaults_to_ha_noi_when_the_draft_has_none", async () => {
    renderApp("/trips/new");
    expect(await screen.findByLabelText("Starting from")).toHaveValue("Hà Nội");
  });

  it("prefills_from_conversation_draft_and_card_place", async () => {
    mockDb.conversations[0] = {
      ...(mockDb.conversations[0] as (typeof mockDb.conversations)[number]),
      request_draft: { travelers: 4, start_date: "2027-01-10", length_days: 4, travel_styles: ["food"] },
    };
    renderApp({ pathname: "/trips/new", search: `?conversation=${SEED_CONVERSATION_ID}`, state: { place: BANGKOK } });
    expect(await screen.findByLabelText("Travelers")).toHaveValue(4);
    expect(screen.getByLabelText("End date")).toHaveValue("2027-01-13");
    expect(screen.getByRole("checkbox", { name: "Food" })).toBeChecked();
    expect(screen.getByRole("combobox", { name: "Destination" })).toHaveValue("Bangkok");
  });

  it("get_ideas_creates_conversation_with_current_values", async () => {
    const { user } = renderApp("/trips/new");
    await user.clear(screen.getByLabelText("Starting from"));
    await user.type(screen.getByLabelText("Starting from"), "Huế");
    await user.click(screen.getByRole("button", { name: "Not sure where? Get ideas" }));
    await waitFor(() => expect(mockDb.conversations).toHaveLength(2));
    expect(mockDb.conversations.at(-1)?.request_draft).toMatchObject({ origin: "Huế", travelers: 2 });
  });

  it("quota_429_shows_try_again_tomorrow", async () => {
    mockDb.setQuotaBlockedUntil(new Date(Date.now() + 3_600_000).toISOString());
    const { user } = renderApp("/trips/new");
    await pickPlace(user, "da la", /Đà Lạt/);
    await fillRequired(user);
    await user.click(screen.getByRole("button", { name: "Plan this trip" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We've hit today's free AI limit. Please try again tomorrow.");
  });

  it("abroad_destination_shows_two_currency_hint", async () => {
    const { user } = renderApp("/trips/new");
    await pickPlace(user, "bang", new RegExp(BANGKOK.name));
    expect(screen.getByText("Prices will show in VND and THB")).toBeInTheDocument();
  });

  it("places_error_shows_in_the_list", async () => {
    server.use(
      http.get(apiUrl("/places"), () =>
        HttpResponse.json({ success: false, data: null, error: { code: "rate_limited", message: "x" }, meta: null }, { status: 429 }),
      ),
    );
    const { user } = renderApp("/trips/new");
    await user.type(screen.getByRole("combobox", { name: "Destination" }), "da");
    expect(await screen.findByText(/too many requests/i, {}, { timeout: 2000 })).toBeInTheDocument();
  });
});
