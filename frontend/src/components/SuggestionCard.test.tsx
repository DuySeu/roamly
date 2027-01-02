import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Language, RealTrips, SuggestionCard as Card } from "../api/api.types.ts";
import { renderWithProviders } from "../test/renderWithProviders.tsx";
import { SuggestionCard } from "./SuggestionCard.tsx";

const CARD: Card = {
  name: "Quy Nhơn",
  country_code: "VN",
  fit: { level: "good", label: "Great for a beach break" },
  length_days: 4,
  est_cost_per_person_vnd: "4000000",
  best_months: [],
  source_ids: [],
};
const REAL: RealTrips = { trips: 4, basis: "actual", cost_per_person_vnd: 3_900_000, includes_travel: true, min_days: 3, max_days: 4 };

// Render a card with these real trips and return its line about them, null when there is none
function realTripLine(real?: Partial<RealTrips>, lang: Language = "vi"): string | null {
  const card = real ? { ...CARD, real_trips: { ...REAL, ...real } } : CARD;
  renderWithProviders(<SuggestionCard card={card} number={1} isBusy={false} onPlan={() => undefined} />, lang);
  // Intl puts a no-break space before the currency sign
  return screen.queryByText(/chuyến đi thật|real trips/)?.textContent?.replace(/\u00a0/g, " ") ?? null;
}

it("shows_what_real_trips_cost", () => {
  expect(realTripLine({})).toBe("Từ 4 chuyến đi thật: khoảng 3.900.000 ₫/người, 3-4 ngày");
});

it("shows_the_line_in_english", () => {
  expect(realTripLine({}, "en")).toBe("From real trips (4): about ₫3,900,000/person, 3-4 days");
});

it("says_when_the_cost_was_only_planned", () => {
  expect(realTripLine({ basis: "planned", max_days: 3 })).toBe("Từ 4 chuyến đi thật: chi phí dự kiến khoảng 3.900.000 ₫/người, 3 ngày");
});

it("says_when_travel_is_not_included", () => {
  expect(realTripLine({ includes_travel: false })).toBe("Từ 4 chuyến đi thật: khoảng 3.900.000 ₫/người, 3-4 ngày (chưa gồm tiền đi lại)");
});

it("leaves_the_cost_out_when_unknown", () => {
  expect(realTripLine({ basis: null, cost_per_person_vnd: null, includes_travel: false })).toBe("Từ 4 chuyến đi thật: 3-4 ngày");
});

it("has_no_real_trip_line_without_the_field", () => {
  expect(realTripLine()).toBeNull();
});
